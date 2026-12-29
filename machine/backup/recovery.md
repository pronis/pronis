# Backup & Recovery

Use **Marketplace → Backup & Recovery**, then **Trust and spend → Backup & Recovery → Open privately** on your own desktop. Closed, the panel says how far along you are, what gets copied, how much space it takes and how often it runs, with counts and sizes only; names and places show once it is open. Setting it up can wait: nothing is copied until you start, so you can close the panel and come back later. Nothing is protected just because the addon is on. Keep existing copies. This is a file recovery tool, not a whole-machine image. See also [the store-by-store recovery guide](../../docs/how-to/back-up-and-restore.md).

## Plan with a few questions

If you don't have a saved plan, **Guided planning** on **Status** asks about documents, photos, phone transfers and drives. It uses fixed choices, not a model or outside service. Don't enter paths or keys; choose those only in local setup. You can skip the interview and go straight to **Devices**.

With no drive, the interview explains what to get; it won't start a plan. With one drive, plan one primary copy. With two drives at the same site, the draft still uses just one; the second is an unused spare, not protection against fire or theft. If you have a trusted place away from home, you can plan a second encrypted copy to update and return there yourself. Allow time to retrieve it, and don't count on it before you've verified it and taken it offsite.

**Continue with this draft** fills in file types and suggested storage. **Storage** reminds you of your recovery goals but leaves the hours blank. Confirm permissions and sizes, enter exact hours and, for rotation, choose an offsite loss window you can meet. Phone photos still need a complete manual export. The interview neither sets up Nextcloud nor recovers it as a service.

Press **Review plan** twice in **Access** to save the completed plan and see its risks. Leaving the cockpit page or hiding the private view discards unsaved answers and requires **Open privately** again. Leaving does not undo a save you already submitted. Accepting the risks and opening local setup are separate steps.

## Make the first copy

1. In **Devices** and **Data**, include absent devices. Choose only data you control. Give each set a separate folder or one SQLite database. Set a hard limit in GiB, rounded up. Manual and rebuild choices leave gaps. Never choose your home, live app trees, keys, password stores or secret material. The worker does not recognise every sensitive file.
2. For phones, download originals and make a complete app export to a dedicated folder. Test importing it separately. Oldest file time normally dates the handoff. If a new transfer preserves old photo dates, select **New export with older files** in local setup immediately after transferring, verify the folder and confirm. The date applies only to those exact contents. Do not redate stale files. A confirmation alone is not a backup.
3. In **Storage** choose a primary destination and optionally a second disk to rotate or an independent mounted server. Set separate local and rotation loss windows. A single destination is valid but a fire can take everything. Confirm your access plan, then review each risk individually. Defer blocks setup. Saving the same answers leaves automation alone. Changes stop it: review again, repeat verification and explicitly restart, or **Pause automation** to dismiss the reminder.
4. **Open local setup**. On Fedora you can request the signed distribution Restic package through the system dialog; elsewhere install it yourself first: `sudo apt install restic` on Debian or Ubuntu, `sudo pacman -S restic` on Arch. While restic is missing, setup (`install.sh`) names it with the other system packages it cannot install. When the addon is switched on and no backup exists yet, one desktop notification says so, with the command while restic is missing; it is never repeated. The setup card still lists the row but never opens for it: a backup is set up when you have time to do it properly. Choose prepared locations. Check paths, free space and ownership. No formatting, server setup, pruning or replacement of old copies. Save the mapping and generate independent passwords. Only the desktop handles paths and password files.
5. Keep `primary.key` and, if used, `second.key` on separate encrypted removable storage with Unix permissions. These files are not encrypted themselves. Use the copy button, safely eject, reconnect and verify independent access before confirming. **No key means no recovery.** Keep a copy away from this site and separate from the repositories.
6. Approve the exact backup. The login manager runs it independently of the cockpit, reads the encrypted data and compares a temporary restore with the captured files. Keep disks attached and stay signed in. If the window closes, reopen Status after the check. A missing user manager or unverified unit blocks execution. Save and print the private recovery card; fill in locations, pairing, helpers and application versions, not passwords. Update it after changes. Rehearse on a clean spare.

## Check and stop

- Only **Allow automatic backups** authorises the verified scope. The native `pronis-backup.timer` checks every 15 minutes; capture is due halfway through the local loss window. Sleep and logout can delay it. A missed timer event can catch up on return. Wait for a recorded automatic capture, not just an active timer. Neither the cockpit nor a model needs to be running. Closing the cockpit leaves automation alone. Switching the addon off stops its units; turning it on can resume permission. **Pause automation** revokes permission without deleting copies. Pause before disabling if you want to stay manual.
- Status distinguishes metadata checks from restored generations. Initial proof, deliberate rotation checks and periodic full checks use a restore; routine checks do not prove every byte. A partial generation can protect today's laptop changes without yesterday's phone. Check each set's date and ID. Missing sets need an older snapshot; no usable sets means no new recovery point. Reconnect and refresh exports for the next due run. A new complete proof is required before starting automation.
- **Review rotation refresh** copies the last committed primary snapshot, not live files. The primary continues while the disk is away. After verification, return it offsite and confirm custody in Status. A failed refresh never proves custody. Check the second copy's own oldest data, missing sets and due date.
- Reconnect the original disk at the same path. Check available space and passwords. Never initialise over an inaccessible repository. An interrupted write is reconciled by tag before another snapshot. After three automatic attempts for the same generation, pause and retry primary verification in local setup. A held server check does not stop local captures; it retries on a new primary generation. Set aside an attempt only after checking the cause. This does not repair corruption or delete history. Notices are best effort; check Status after wake, upgrades and disk changes.

## Storage and upgrades

Use dedicated owner-only directories on independent disks. Plan changes require selecting folders again; reselect the original repository locations. Replacing a failed destination or changing its mount path is not a supported remap. Owner-mounted FAT/exFAT is only for encrypted repositories, never the recovery card or passwords. Others with write access could destroy a repository. Use a private, pre-paired NFS or SMB mount per client with a stable server address and restricted access. The worker checks drive identity, filesystem UUID or remote endpoint and repository ID. Unsupported identities, such as a mapper without a single identifiable backing disk, are refused. Different addresses or IDs cannot prove separate hardware or sites: check these yourself.

Use owner-controlled sources, not shared writable groups. Links, special files, hidden configuration and recognised key files block a set. A key you cannot replace, such as an app signing key, is copied once instead, encrypted with its own passphrase (for example `tar -cf - <folder> | gpg --symmetric -o <name>.tar.gpg`), to the separate storage that holds `primary.key`, and checked by decrypting it once; a scheduled backup would copy it into every snapshot and destination. Common desktop metadata such as `.DS_Store` is skipped. Split sets above 100,000 files and folders, 128 nested folders or 32 MiB of relative names. Reserve space locally for staging and a restore plus headroom. Temporary plaintext is on the private home filesystem: use disk encryption. If an interruption leaves a repository locked, wait for any active writers to finish. Consult the Restic documentation before clearing a stale lock, never while a writer may be running. A watcher and unit cleanup remove recorded scratch on interruption; after power loss the next desk access reconciles it. A replaced directory is not deleted. No secure erasure is promised.

Private state lives under `~/.local/state/pronis/backup`, including `routes.json`, any revised maps and the active keys. Do not edit or sync it. The addon runs the checkout worker, not a second installed copy. Trusted system Restic updates do not require reapproval. If upgrading the old preview, pause first and retire `pronis-recovery.timer` in the user service manager. Keep old keys, cards and disks. The old review cannot be reused. The old timer cannot inherit new approval. Review the selected sets again in the original order, use the same destinations and verify the original repositories in setup. Rehearse a restore before authorising automation. Never delete the only recovery point to resolve an upgrade error.

## Recover without this application

On a clean isolated computer, install trusted Restic. Keep sync off. Retrieve the independent password file and mount the disk or reconnect the paired storage. `REPO` is the client folder containing `config`, not its parent. `KEY` is the matching password file, **not** its contents. Substitute your own paths below. Stop on any error and try the other copy. Do not initialise, prune, unlock forcibly or repair the original.

```sh
umask 077
REPO=/mounted/backup/client-directory
KEY=/separate/private/primary.key
restic -r "$REPO" -p "$KEY" snapshots
restic -r "$REPO" -p "$KEY" check --read-data
```

Choose a snapshot from before the loss. Inspect its numbered folders with `restic ls`. Do not assume the newest generation contains every set. Repeat in a **new empty directory for each ID** if you need an older deleted file or the last phone handoff.

```sh
ID=chosen-snapshot-id
restic -r "$REPO" -p "$KEY" ls "$ID"
OUT=$(mktemp -d "$HOME/recovery.XXXXXXXX") || exit 1
restic -r "$REPO" -p "$KEY" restore "$ID" --target "$OUT" --verify
```

Compare files and dates, open samples, run SQLite `PRAGMA integrity_check` on a separate copy of `database.sqlite`, and test application imports in a clean profile. Do not overwrite live files. Switch over only after verification, then rehearse access without the original machine.
