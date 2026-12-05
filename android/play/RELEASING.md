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

## Tagged internal updates

Increment Android’s version code and the last part of the version name. Add tester-facing release notes to `android/play/notes/VERSION.txt` in the same commit, in English, up to 500 characters. Push the change to `main` and wait for CI. Tag that commit with the Android version, for example `android-v0.0.16`, and push the tag.

Android CI validates the tag and release notes, builds the bundle, and runs its emulator tests. The `play-internal` environment signs the tested bundle and publishes it with those notes to Google Play’s internal track. A push to `main` runs tests only. A rerun of an already published version checks the notes and keeps the existing release.

The environment uses GitHub OIDC and an app-scoped Google Play testing publisher. It holds the Play upload keystore and its password as encrypted environment secrets. Google Play delivers updates to opted-in accounts. [Google Play internal testing](https://support.google.com/googleplay/android-developer/answer/9845334?hl=en)

## Feature graphic

Upload `android/play/listing/feature-graphic.png` as the store listing’s feature graphic. Google Play takes a 1024 × 500 px JPEG or PNG without transparency. To change the tagline or layout, edit `android/play/generate-feature-graphic.swift` and run it from the repository root with `xcrun swift android/play/generate-feature-graphic.swift`. The script rewrites the PNG and its all-vector SVG source from the bunny in `design/icons/lift-off.svg`, with the name set in Fredoka and the tagline in DM Sans, both from `design/fonts`.
