# Device testing

Use the Linux CI emulator for Android UI tests. On macOS, use Gradle for builds, unit tests, and lint, and use the native companion for local-network pairing. Keep Android Debug Bridge and Android emulator processes off the Mac. Even device discovery can start a persistent ADB server. A macOS watchdog diagnostic linked that server to a kernel lock cycle with a VPN process during physical-device testing.

For physical checks, use the phone's own controls and the Mac companion's QR code over the local network.
