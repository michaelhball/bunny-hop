package dev.bunnyhop

import android.content.SharedPreferences
import android.content.ContentResolver
import android.provider.Settings
import java.net.URI
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.io.IOException
import java.net.URL
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

class MacError(message: String, val status: Int) : IOException(message)

data class Pairing(val host: String, val port: Int, val fingerprint: String, val invite: String) {
    companion object {
        fun isLanHost(host: String): Boolean {
            val parts = host.split('.')
            return parts.size == 4 &&
                parts.all { it.matches(Regex("0|[1-9][0-9]{0,2}")) && it.toInt() <= 255 } &&
                parts.first().toInt() in 1..223 && parts.first() != "127"
        }

        fun parse(input: String): Pairing {
            val uri = URI(input.trim())
            require(uri.scheme == "bunnyhop" && uri.rawAuthority == "pair" && uri.path.isNullOrEmpty() && uri.fragment == null)
            val fields = uri.rawQuery.orEmpty().split('&').map { it.split('=', limit = 2) }
            require(fields.size == 4 && fields.all { it.size == 2 } && fields.map { it[0] }.toSet().size == 4)
            val args = fields.associate { it[0] to it[1] }
            val host = args["host"].orEmpty()
            require(isLanHost(host))
            val port = args["port"]?.toIntOrNull()
            require(port in 1..65535)
            val fp = args["fp"].orEmpty()
            val invite = args["invite"].orEmpty()
            require(fp.matches(Regex("[a-f0-9]{64}")) && invite.matches(Regex("[A-Za-z0-9_-]{43}")))
            return Pairing(host, port!!, fp, invite)
        }
    }
}

class MacConnection private constructor(private val url: String, private val token: String, val fingerprint: String,
                                        private val resolver: ContentResolver) {
    val host = URL(url).host
    val port = URL(url).port
    // Android's HTTPS pool keys connections on the verifier and socket factory.
    private val hostnameVerifier = host.let { expectedHost ->
        HostnameVerifier { requestHost, _ -> requestHost == expectedHost }
    }
    fun atAddress(address: String): MacConnection {
        require(Pairing.isLanHost(address)) { "Enter the IPv4 address shown in bunnyhop Settings on your Mac." }
        return MacConnection("https://$address:$port", token, fingerprint, resolver)
    }

    fun encryptedPairing(): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        val data = JSONObject().put("url", url).put("token", token).put("fp", fingerprint).toString()
        return Base64.encodeToString(cipher.iv + cipher.doFinal(data.toByteArray()), Base64.NO_WRAP)
    }
    @Volatile var cipherSuite: String? = null
        private set
    private val sockets = run {
        val endpoint = URL(url)
        require(endpoint.protocol == "https" && Pairing.isLanHost(endpoint.host))
        require(fingerprint.matches(Regex("[a-f0-9]{64}")))
        val expected = fingerprint.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
        val trust = object : X509TrustManager {
            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
            override fun checkClientTrusted(chain: Array<X509Certificate>, auth: String) =
                throw CertificateException("Client certificates unsupported")
            override fun checkServerTrusted(chain: Array<X509Certificate>, auth: String) {
                val cert = chain.firstOrNull() ?: throw CertificateException("Missing Mac certificate")
                cert.checkValidity()
                if (!MessageDigest.isEqual(expected, MessageDigest.getInstance("SHA-256").digest(cert.encoded)))
                    throw CertificateException("Mac identity changed. Scan a new pairing code.")
            }
        }
        SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }.socketFactory
    }

    fun request(path: String, post: Boolean = false, source: String = "", body: JSONObject? = null,
                tmuxSession: String = "", codexIDs: List<String> = emptyList()): JSONObject {
        val conn = URL(url + path).openConnection() as HttpsURLConnection
        try {
            conn.sslSocketFactory = sockets
            // TLS authenticates the exact leaf certificate from the locally scanned QR.
            conn.hostnameVerifier = hostnameVerifier
            conn.connectTimeout = 3000
            conn.readTimeout = if (!post && path.startsWith("/apps/")) 50000 else 8000
            conn.instanceFollowRedirects = false
            conn.setRequestProperty("Authorization", (if (path == "/pair") "Pair " else "Bearer ") + token)
            if (path == "/pair" || path == "/state") {
                val model = android.os.Build.MODEL.filter { it in ' '..'~' }.take(64)
                val name = runCatching { Settings.Global.getString(resolver, Settings.Global.DEVICE_NAME) }
                    .getOrNull()?.trim()?.takeIf { it.isNotEmpty() }?.take(64) ?: model
                conn.setRequestProperty("X-Bunny-Hop-Model", if (name.all { it in ' '..'~' }) name else model)
                conn.setRequestProperty("X-Bunny-Hop-Device-Name", Base64.encodeToString(name.toByteArray(Charsets.UTF_8),
                    Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING))
            }
            if (path == "/state" && codexIDs.isNotEmpty()) {
                conn.setRequestProperty("X-Bunny-Hop-Codex", if (codexIDs.size > 96) "all" else codexIDs.joinToString(","))
            }
            if (source.isNotEmpty()) conn.setRequestProperty("X-Bunny-Hop-Source", source)
            if (tmuxSession.isNotEmpty()) conn.setRequestProperty("X-Bunny-Hop-Session", tmuxSession)
            if (post) {
                conn.requestMethod = "POST"
                conn.doOutput = true
                val bytes = body?.toString()?.toByteArray(Charsets.UTF_8)
                if (bytes != null) conn.setRequestProperty("Content-Type", "application/json")
                conn.setFixedLengthStreamingMode(bytes?.size ?: 0)
                conn.outputStream.use { if (bytes != null) it.write(bytes) }
            }
            val status = conn.responseCode
            cipherSuite = conn.cipherSuite
            val stream = if (status == 200) conn.inputStream else conn.errorStream
            val result = stream?.bufferedReader()?.use { JSONObject(it.readText()) }
                ?: throw MacError("Mac returned HTTP $status", status)
            if (status != 200) throw MacError(result.optString("error", "Mac returned HTTP $status"), status)
            return result
        } catch (e: Exception) { conn.disconnect(); throw e }
    }

    companion object {
        private const val ALIAS = "bunny-hop-mac"
        private fun key(): SecretKey {
            val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
            val generator = KeyGenerator.getInstance("AES", "AndroidKeyStore")
            generator.init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
            return generator.generateKey()
        }
        fun pair(p: Pairing, prefs: SharedPreferences, resolver: ContentResolver): MacConnection {
            val url = "https://${p.host}:${p.port}"
            val token = MacConnection(url, p.invite, p.fingerprint, resolver).request("/pair", true).getString("token")
            require(token.matches(Regex("[A-Za-z0-9_-]{43}")))
            val connection = MacConnection(url, token, p.fingerprint, resolver)
            check(prefs.edit().putString("pairedMac", connection.encryptedPairing()).remove("code").commit())
            return connection
        }
        fun restore(prefs: SharedPreferences, resolver: ContentResolver): MacConnection? {
            if (prefs.contains("code")) prefs.edit().remove("code").apply()
            val encrypted = prefs.getString("pairedMac", null) ?: return null
            return runCatching {
                val bytes = Base64.decode(encrypted, Base64.NO_WRAP)
                val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes.copyOfRange(0, 12)))
                val data = JSONObject(String(cipher.doFinal(bytes.copyOfRange(12, bytes.size))))
                val url = data.getString("url")
                if (URL(url).host.startsWith("127.")) {
                    // Retire saved USB forwards while preserving the user's pages and pins.
                    prefs.edit().remove("pairedMac").apply()
                    null
                } else {
                    MacConnection(url, data.getString("token"), data.getString("fp"), resolver)
                }
            }.getOrNull()
        }
    }
}
