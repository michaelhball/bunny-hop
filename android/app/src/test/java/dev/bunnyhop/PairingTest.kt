package dev.bunnyhop

import org.junit.Assert.*
import org.junit.Test

class PairingTest {
    private val link = "bunnyhop://pair?host=192.168.1.8&port=47832&fp=" + "a".repeat(64) + "&invite=" + "b".repeat(43)
    @Test fun acceptsLocalQr() { assertEquals("192.168.1.8", Pairing.parse(link).host) }
    @Test fun rejectsForwardedAndNonUnicastDestinations() {
        for (host in listOf("127.0.0.1", "127.1.2.3", "0.0.0.0", "224.0.0.1", "0177.0.0.1")) {
            assertTrue(runCatching { Pairing.parse(link.replace("192.168.1.8", host)) }.isFailure)
        }
    }
    @Test fun remoteAddressesMustBeOnAnAttachedNetwork() {
        assertTrue(Pairing.canContactOnLan("10.0.2.2"))
        assertTrue(Pairing.canContactOnLan("192.168.1.8"))
        assertFalse(Pairing.canContactOnLan("127.0.0.1"))
        assertFalse(Pairing.canContactOnLan("203.0.113.82"))
    }

    @Test fun rejectsMalformedTargets() {
        for (invalid in listOf(link.replace("47832", "65536"), link.replace("192.168.1.8", "example.com"),
                link.replace("bunnyhop:", "http:"), link + "&host=127.0.0.1", link + "#fragment", link.dropLast(1))) {
            assertTrue(runCatching { Pairing.parse(invalid) }.isFailure)
        }
    }
}
