# Saves Backuper

A **Borderlands 3** mod for the [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) that automatically backs up your save files.

This is a port of plu5's Borderlands 2 mod [Saves Backuper](https://github.com/plu5/p-borderlands/tree/main/SavesBackuper).

## Features

### Backups
- Each time you launch the game, your whole save folder is zipped into a timestamped backup, such as `Borderlands3Backup_2026-12-25_21-30-05.zip`. This happens as soon as your mods have loaded.
- Each time you quit to the main menu, your saves are backed up again if they've changed since the last backup. The mod waits for the game to finish saving first. If you press Quit on the main menu while this backup is still running, the game pauses for a few seconds to let it finish.
- If you quit straight to desktop from the pause menu, those saves are backed up the next time you launch the game.
- Your save files are only ever read, never changed. Each backup is checked against your saves before it's kept.
- **Back Up Now**: makes a backup straight away.
- **Open Backup Folder**: opens the backup folder in File Explorer.
- **Back Up On Game Launch**: backs up each time the game starts (on by default).
- **Back Up On Quit To Main Menu**: backs up when you quit to the main menu, if your saves have changed (on by default).
- **Skip If Unchanged**: doesn't make a new backup if your saves are identical to the latest one (on by default).

### Old Backups
- Every backup is kept by default.
- **Delete Old Backups**: when on, moves the oldest backups to the Recycle Bin so only *Backups To Keep* remain (off by default). At most 2 are removed per new backup, so your history is never wiped in one go.
- **Backups To Keep**: how many backups to keep when *Delete Old Backups* is on (1-100, default 10).
- On drives without a Recycle Bin (such as network drives or USB sticks), old backups are left in place.
- Renamed backups are never removed. To keep a backup forever, add something like `keep_` to the front of its name.

### Folders
- Saves are read from `Documents\My Games\Borderlands 3\Saved\SaveGames` (Steam and Epic). This includes every account's characters and `profile.sav` (bank, Guardian Rank and cosmetics).
- Backups are saved to `Documents\My Games\Borderlands 3\SaveGames Backups`
- A Documents folder that has been moved (to OneDrive or another drive, for example) is still found.
- **Folders**: shows the folders in use, and lets you change or reset them. To use a different folder, right-click it in File Explorer, choose **Copy as path**, then press **Set Save Folder From Clipboard** or **Set Backup Folder From Clipboard**.

## Restoring a Backup
1. Quit the game.
2. Open the backup zip and copy the folders inside it into your `SaveGames` folder, replacing the existing ones.
3. If Steam or Epic reports a cloud save conflict, choose the files on your PC.

## Requirements

- Borderlands 3
- [oak-mod-manager](https://github.com/bl-sdk/oak-mod-manager) (the Python SDK)

## Installation

1. Download [`SavesBackuper.sdkmod`](https://github.com/OngoGablogian/OngoBL3Mods/raw/refs/heads/main/Saves%20Backuper/SavesBackuper.sdkmod) from this repository.
2. Copy it into the `sdk_mods` folder inside your Borderlands 3 install folder.
3. Start the game and open **Mods** from the main menu.
4. Choose **Saves Backuper** and make sure it's enabled.

## Co-op
- Not tested in co-op yet.

## Credits
- **plu5** for the original Borderlands 2 [Saves Backuper](https://github.com/plu5/p-borderlands/tree/main/SavesBackuper).
