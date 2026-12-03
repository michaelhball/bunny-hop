# Device testing

Use the Linux CI emulator for Android UI tests. On macOS, use Gradle for builds, unit tests, and lint, and use the native companion for local-network pairing. Keep Android Debug Bridge and Android emulator processes off the Mac. Even device discovery can start a persistent ADB server. A macOS watchdog diagnostic linked that server to a kernel lock cycle with a VPN process during physical-device testing.

Pair real phones with the Mac companion over the local network. For an explicitly requested in-place test install on an already authorized phone, use a short-lived direct USB package-installer client with macOS network access denied. Verify the installed version and APK checksum with Android's package manager. MTP file transfer alone only stages an APK in Downloads.

Run automated browser-window closure tests in a separate browser process with a disposable profile. Closing a scratch window in the user's running Brave process during device testing crashed that process and required tab restoration. The window-identity fixtures in `mac/tests/mac_apps.test.js` also cover stale pins and same-title replacements.

# Pre-release versions

Starting at 0.0.6, advance the last component independently on each platform being released (0.0.7, 0.0.8, 0.0.9 and so on) until the first release. Increase Android’s versionCode and the Mac’s CFBundleVersion for each respective build.
