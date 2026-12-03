package dev.bunnyhop

import org.junit.Assert.*
import org.junit.Test

class PairingTest {
    private val link = "bunnyhop://pair?host=192.168.1.8&port=47832&fp=" + "a".repeat(64) + "&invite=" + "b".repeat(43)
    @Test fun acceptsLocalQr() { assertEquals("192.168.1.8", Pairing.parse(link).host) }
    @Test fun usbKeepsMacIdentityAndInvite() {
        val pairing = Pairing.parse(link)
        val usb = pairing.overUsb()
        assertEquals("127.0.0.1", usb.host)
        assertEquals(pairing.port, usb.port)
        assertEquals(pairing.fingerprint, usb.fingerprint)
        assertEquals(pairing.invite, usb.invite)
    }
    @Test fun rejectsMalformedTargets() {
        for (invalid in listOf(link.replace("47832", "65536"), link.replace("192.168.1.8", "example.com"),
                link.replace("bunnyhop:", "http:"), link + "&host=127.0.0.1", link + "#fragment", link.dropLast(1))) {
            assertTrue(runCatching { Pairing.parse(invalid) }.isFailure)
        }
    }
}
