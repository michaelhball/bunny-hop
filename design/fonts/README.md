# Fonts

Fredoka sets the name bunnyhop wherever an app or a piece of artwork shows it as a title, and nothing else. DM Sans sets every other line in the Android and iPhone apps and in brand artwork, such as the tagline on the Google Play feature graphic. The Mac companion keeps Apple's system font. Text that the system draws, such as Mac window title bars, menus, tooltips and iPhone alerts, keeps the system font even when it contains the name.

`Fredoka-Variable.ttf` and `DMSans-Variable.ttf` come from Google Fonts (`ofl/fredoka` and `ofl/dmsans` in github.com/google/fonts). Fredoka has width and weight axes; DM Sans has optical size and weight axes. Their SIL Open Font Licenses, in `Fredoka-OFL.txt` and `DMSans-OFL.txt`, allow use in artwork, apps and websites.

`make_dm_sans_static.py` cuts `DMSans-Regular.ttf`, `DMSans-Medium.ttf`, `DMSans-SemiBold.ttf` and `DMSans-Bold.ttf` from the variable font at its 14 pt text design. The iPhone app looks fonts up by PostScript name, and Android picks bold from a family of separate weights, so both need one file per weight. The iPhone app bundles Fredoka and these four files directly. The Android app bundles copies in `res/font`: `fredoka.ttf`, and `dm_sans_regular.ttf` and `dm_sans_bold.ttf` in the `dm_sans` family.
