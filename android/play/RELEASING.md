# bunnyhop on Google Play

The Android listing uses `com.agiantbunny.hop`. The app’s name is **bunnyhop**.

## Build a signed bundle

On the release Mac, increment Android’s version code and the last part of the version name in `android/app/build.gradle`. Run from the repository root.

```sh
python3 android/play/sign_bundle.py build --out-dir ~/Downloads/bunnyhop
```

The command builds the release AAB, signs it with the upload key and verifies its signature. The encrypted keystore lives in `~/Library/Application Support/bunnyhop-release/play-upload.p12`. Its password is in the Mac Keychain under `dev.bunnyhop.play-upload`. Preserve the keystore and its Keychain entry in an encrypted backup. The `init-key` command provisions these once on a new app.

## First internal release

In Play Console, open **Testing → Internal testing**, select a tester list containing your Google account, and create a release. Keep Google’s default Play App Signing key. Upload the signed AAB and roll it out to internal testing. Open the tester opt-in link on the phone with the same account and install from Google Play.

If the Mac menu still shows the sideloaded phone pairing, choose **Disconnect…**, then **Pair phone…** and scan the code using the Play copy.

## Subsequent internal updates

Build the next version and upload it to the same track. Testers keep their opt-in, pairing and pages across Play updates.

For uploads from the release Mac, install fastlane, enable the Google Play Developer API for the publishing project, and grant the publisher **Release apps to testing tracks** for bunnyhop in Play Console. Pass its Google credentials file to the command below. An external-account credentials file can use Workload Identity Federation. Keep all credentials outside the checkout.

```sh
python3 android/play/sign_bundle.py publish-internal ~/Downloads/bunnyhop/bunnyhop-VERSION.aab --credentials /path/to/credentials.json
```

This command verifies the upload signature and publishes to the internal track. Google Play delivers the update to opted-in accounts. [Google Play internal testing](https://support.google.com/googleplay/android-developer/answer/9845334?hl=en) · [Google Play API access](https://developers.google.com/android-publisher/getting_started)
