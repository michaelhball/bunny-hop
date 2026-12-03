package dev.bunnyhop

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import android.os.Handler
import android.os.Looper
import java.net.Inet4Address

/** Briefly look for the paired certificate's Bonjour service after a connection failure. */
@Suppress("DEPRECATION")
class MacDiscovery(context: Context) {
    private val nsd = context.getSystemService(NsdManager::class.java)
    private val ui = Handler(Looper.getMainLooper())
    private var active: NsdManager.DiscoveryListener? = null
    private val timeout = Runnable { stop() }

    fun start(mac: MacConnection, found: (List<String>) -> Unit) {
        if (active != null) return
        val name = "bunny-hop-" + mac.fingerprint.take(24)
        val listener = object : NsdManager.DiscoveryListener {
            var resolving = false
            override fun onDiscoveryStarted(type: String) {}
            override fun onDiscoveryStopped(type: String) {}
            override fun onStopDiscoveryFailed(type: String, error: Int) {}
            override fun onServiceLost(service: NsdServiceInfo) {}
            override fun onStartDiscoveryFailed(type: String, error: Int) { ui.post { if (active === this) stop() } }
            override fun onServiceFound(service: NsdServiceInfo) {
                if (service.serviceName != name && !service.serviceName.startsWith("$name (")) return
                ui.post {
                    if (active !== this || resolving) return@post
                    resolving = true
                    val search = this
                    val resolve = object : NsdManager.ResolveListener {
                        override fun onResolveFailed(info: NsdServiceInfo, error: Int) { ui.post { resolving = false } }
                        override fun onServiceResolved(info: NsdServiceInfo) {
                            val hosts = if (Build.VERSION.SDK_INT >= 34) info.hostAddresses else listOfNotNull(info.host)
                            val addresses = hosts.filterIsInstance<Inet4Address>().mapNotNull { it.hostAddress }
                                .filter { it != mac.host && Pairing.isLanHost(it) }.distinct().take(4)
                            ui.post {
                                resolving = false
                                if (active === search && info.port == mac.port && addresses.isNotEmpty()) {
                                    stop()
                                    found(addresses)
                                }
                            }
                        }
                    }
                    runCatching { nsd.resolveService(service, resolve) }.onFailure { resolving = false }
                }
            }
        }
        active = listener
        runCatching { nsd.discoverServices("_bunny-hop._tcp", NsdManager.PROTOCOL_DNS_SD, listener) }
            .onSuccess { ui.postDelayed(timeout, 7000) }.onFailure { stop() }
    }

    fun stop() {
        ui.removeCallbacks(timeout)
        val listener = active ?: return
        active = null
        runCatching { nsd.stopServiceDiscovery(listener) }
    }
}
