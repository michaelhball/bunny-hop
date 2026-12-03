package dev.bunnyhop

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.util.LruCache
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.Executors

/** A whole-app pin and all its window pins share the Mac's copy of its icon. */
class AppIcons(private val directory: File) {
    private val worker = Executors.newSingleThreadExecutor()
    private val ui = Handler(Looper.getMainLooper())
    private val memory = LruCache<String, Bitmap>(48)
    private val waiting = mutableMapOf<String, MutableList<(Bitmap) -> Unit>>()

    fun load(mac: MacConnection, app: String, show: (Bitmap) -> Unit) {
        if (!app.matches(Regex("[a-zA-Z0-9._-]{1,255}"))) return
        val key = mac.fingerprint + "/" + app
        memory.get(key)?.let { show(it); return }
        waiting[key]?.let { it.add(show); return }
        waiting[key] = mutableListOf(show)
        worker.execute {
            val bitmap = runCatching {
                val filename = MessageDigest.getInstance("SHA-256").digest(key.toByteArray())
                    .joinToString("") { "%02x".format(it) }
                val file = File(directory, filename)
                val cached = if (file.isFile && file.length() in 1..65536) decode(file.readBytes()) else null
                cached ?: run {
                    val encoded = mac.request("/icons/$app").getString("png")
                    require(encoded.length in 1..90000)
                    val png = Base64.decode(encoded, Base64.DEFAULT)
                    val downloaded = requireNotNull(decode(png))
                    runCatching { directory.mkdirs(); file.writeBytes(png) }
                    downloaded
                }
            }.getOrNull()
            ui.post {
                val views = waiting.remove(key) ?: return@post
                if (bitmap != null) { memory.put(key, bitmap); views.forEach { it(bitmap) } }
            }
        }
    }

    private fun decode(png: ByteArray): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(png, 0, png.size, bounds)
        if (bounds.outWidth != 96 || bounds.outHeight != 96 || bounds.outMimeType != "image/png") return null
        return BitmapFactory.decodeByteArray(png, 0, png.size)
    }

    fun close() { waiting.clear(); worker.shutdownNow() }
}
