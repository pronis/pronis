# Backup & Recovery

Use **Marketplace → Backup & Recovery**, then **Trust and spend → Backup & Recovery → Open privately** on your own desktop. Closed, the panel says how far along you are, what gets copied, how much space it takes and how often it runs, with counts and sizes only; names and places show once it is open. Nothing is protected just because the addon is on. Keep existing copies. This is a file recovery tool, not a whole-machine image. See also [the store-by-store recovery guide](../../docs/how-to/back-up-and-restore.md).

## Make a household plan

If you haven’t saved a plan yet, start at **What do you want to back up?** Choose documents, photos and videos here, or phone photos and videos. Nothing is selected. Choose **Talk it through** and describe your current copies. If you already know which drives to use, **Skip advice** goes straight to the drive plan.

### How the interview works

Choose **Continue planning**. Local rules adapt the questions to your answers. For example, an unconfirmed phone upload prompts a check for delays, and two drives prompt a question about keeping one elsewhere. **Change answers** restarts the discussion. Read **You said** and check the trade-offs. Choosing a drive route opens an editable draft. Saving records the reviewed inventory and goals, not the discussion. Risk decisions are separate. **Practise site loss** in Risks shows a rehearsal prompt without sending a request.

**AI is disabled.** The standard completion service can record request and reply text and forward requests beyond this computer. A local model name is not a privacy guarantee. Neither the interview nor the drill calls it. There is no model download, chat or cloud fallback.

A future opt-in planner would need a separately reviewed, authenticated local-only interface with no forwarding or content storage. For example, use a protected Unix socket to an isolated on-device worker with networking and tools disabled. Send only closed choices and accept only a code from the currently valid options. Test that neither normal calls nor errors leave content in logs, transcripts or caches before enabling it. An adviser must never approve a plan or operation.

### What happens to phone pictures?

1. **Get the originals.** Phone uploads to Nextcloud or another sync service can stall, skip videos or propagate deletions. Compare counts and open recent full-size photos and videos. Download a complete export to a separate local folder outside sync. No server? Copy the originals directly. Refresh that folder before each backup. Pictures that never made it there are not covered.
2. **Protect the export.** The supported route makes independent, encrypted, versioned drive copies. Loss can include the time waiting to upload, export, back up and rotate the second drive. Test importing the files with sync off. The byte comparison cannot prove that all phone originals arrived.
3. **Treat a server as a separate project.** An existing PC, NAS or small server might collect uploads, but someone must provision, secure, power, patch and test it. This desk does not configure Nextcloud, connect clients or monitor ingestion. Restoring that service requires consistent data, configuration and database backups and a tested rebuild. Provisioning, ingestion monitoring and service restore need separate approval and testing; none is part of the drive plan.

### Turn the suggestion into a plan

Choose **Leave phone photos out for now** if you won’t transfer them. You still need at least one folder to back up.

1. Pick one external drive or two you can keep apart. No drive yet? Choose **I don’t have a drive yet → See what I need**. This gives advice without saving a plan. Two folders on one disk are not two independent copies.
2. Check permission for the files and use each folder’s properties to set a size limit in whole GiB. Round up and allow for growth. Choose how much recent work you can lose, how quickly you need to get back to work, and, for two drives, how many days you could lose if your home copy disappeared. These are goals, not promises.
3. Describe current copies and whether you’ve tested access to accounts and credentials without this computer. If you haven’t, say so. You can save the plan, but setup must wait. Don’t enter names, passwords or codes.
4. Check the summary. **Back** and **Change files** edit the draft. **Cancel planning** or **Hide** discards unsaved answers. **Save plan and review risks** writes the plan locally, not a backup. Review each risk separately. **Not yet · defer** holds the whole plan. Press **Save decisions** twice to confirm your choices. A block still needs fixing even if you accept every risk.

Already have a plan? You’ll start at **Status**. To change it or plan more devices, a database or a mounted server, open **Advanced inventory**. Edit **Devices**, **Data**, **Storage** and **Access**, then press **Review plan** twice. A changed plan interrupts automatic backups and requires new approvals and verification. To go back from a blank advanced inventory choose **Guided planning**. Hide first if you intend to discard edits.

## Set up backups in the cockpit

After accepting the plan in **Risks**, choose **Set up backups** from **Status** or **Runbook**. Continue through the plan, locations, checks, passwords and recovery test here. For a saved setup, choose **Resume setup** or **Manage backups**, then **Continue** to check where you left off. This never repeats a backup automatically.

Use a private screen on the owner desktop. **Choose…** opens a private dialog for one location. The cockpit shows which rows are selected, not paths or passwords. Check the exact paths in the desktop dialog before saving. Choosing a location, checking space and saving the mapping do not grant permission to copy passwords, run a backup or automate it. Each requires another local decision. Decline an unexpected prompt. **Show password file locations…** shows where to find the files without displaying their contents.

**Back** lets you review a step. Cancel a picker to keep its previous choice. **Cancel setup**, leaving setup, hiding the panel or disconnecting drops unsaved locations. The setup session expires after 15 minutes. A previously approved job can keep running for hours; keep storage connected and check **Status → Refresh** before repeating anything. A busy desk may not answer until verification finishes. Look for **restored and compared** for each copy, not just a metadata check.

Private dialogs require **GTK 4**, **libadwaita 1.7 or later** and **PyGObject** for the system Python. Sign in locally. If a dialog is missing, check those packages and your desktop session. If the cockpit reports a version mismatch, update the addon, restart the gateway and reload the cockpit.

### Optional separate guide

**GTK 3 only, or an older libadwaita?** From **Status** or **Runbook**, expand **Prefer the separate desktop guide?** and choose **Open local setup**. If already in setup, choose **Cancel setup** first. When the newer toolkit is missing, the separate guide uses GTK 3 in a fresh process with native styling. It uses the same saved plan, path review, offline password steps, restore check and separate permission for automatic backups. Its local chooser uses **Use this location**. A request for a single cockpit dialog never launches the guide.

The separate guide needs system Python with PyGObject and the GTK 3 introspection bindings, or the newer toolkit above. If missing, ask your administrator for the distribution packages (for example `python3-gi` and `gir1.2-gtk-3.0` on Debian). Reopen the guide after installation. No toolkit is installed automatically.

With the newer toolkit the separate guide uses the cockpit theme and light or dark mode at launch unless high contrast calls for native styling. It keeps working when the cockpit closes. Use one route at a time. A launch request, a running process or a closed window is **not a restore result**. When the cockpit returns to the foreground with private Status or Runbook visible and no unsaved edits, it checks for results. If you hid the desk or disconnected, open it privately again.

### Choosing a location

In the newer toolkit use **Choose…** or the separate guide’s folder button beside each item. **Home** opens your folders. **Drives** opens `/run/media` or, if absent, `/media`. If both exist, use **Computer → media** for the other location. You can also use **Computer → run → media**. Open a folder, then **Select** it. For a database choose the file itself. You can also paste a full local path, including a mounted share. The picker shows up to 500 visible entries per folder and does not send paths to the desktop’s recent files list. **New folder** on a destination creates an empty folder immediately, even if you leave setup later.

Check the full paths, not just the final folder names. Back does not undo a saved step. Closing the cockpit does not cancel a backup or restore check already handed to the system. Reopen setup to review progress or results.

## Make the first copy

1. If using **Advanced inventory → Devices** and **Data**, include absent devices. Choose only data you control. Give each set a separate folder or one SQLite database. Set a hard limit in GiB, rounded up. Manual and rebuild choices leave gaps. Never choose your home, live app trees, keys, password stores or secret material. The worker does not recognise every sensitive file.
2. For phones, download originals and make a complete app export to a dedicated folder. Test importing it separately. Oldest file time normally dates the handoff. If a new transfer preserves old photo dates, select **New export with older files** during verification or under **Manage backups** immediately after transferring, verify the folder and confirm. The date applies only to those exact contents. Do not redate stale files. A confirmation alone is not a backup.
3. Check that the selected drives are independent. If using **Advanced inventory → Storage**, choose a primary destination and optionally a second disk to rotate or an independent mounted server. Saving the same answers leaves automation alone. After changes, review again and explicitly restart or choose **Pause automation** to dismiss the reminder.
4. Choose **Set up backups**. On Fedora you can request the signed distribution Restic package through the system dialog; elsewhere install it yourself first: `sudo apt install restic` on Debian or Ubuntu, `sudo pacman -S restic` on Arch. The setup card names the command while it is missing. Choose prepared locations. Check paths, free space and ownership. No formatting, server setup, pruning or replacement of old copies. Save the mapping and generate independent passwords. Only the local backend and private dialogs handle paths and password files.
5. Keep `primary.key` and, if used, `second.key` on separate encrypted removable storage with Unix permissions. These files are not encrypted themselves. Use the copy button, safely eject, reconnect and verify independent access before confirming. **No key means no recovery.** Keep a copy away from this site and separate from the repositories.
6. Approve the exact backup. The login manager runs it independently of the cockpit, reads the encrypted data and compares a temporary restore with the captured files. Keep disks attached and stay signed in. If the window closes, reopen Status after the check. A missing user manager or unverified unit blocks execution. Save and print the private recovery card; fill in locations, pairing, helpers and application versions, not passwords. Update it after changes. Rehearse on a clean spare.

## Check and stop

Open **Status** to check what needs attention. **Metadata only** means the latest backup hasn’t been restored and compared. A missing folder can require an older copy, even when other files passed. Expand **Technical details** for snapshot identifiers, file counts and timer status. **How to recover files** opens the Runbook without starting a restore. For printed instructions, choose **Manage backups → Continue → Create recovery card** after verification. If the machine is lost, use the offline procedure below.

- Only **Allow automatic backups** authorises the verified scope. The native `pronis-backup.timer` checks every 15 minutes; capture is due halfway through the local loss window. Sleep and logout can delay it. A missed timer event can catch up on return. Wait for a recorded automatic capture, not just an active timer. Neither the cockpit nor a model needs to be running. Closing the cockpit leaves automation alone. Switching the addon off stops its units; turning it on can resume permission. **Pause automation** revokes permission without deleting copies. Pause before disabling if you want to stay manual.
- Status distinguishes metadata checks from restored generations. Initial proof, deliberate rotation checks and periodic full checks use a restore; routine checks do not prove every byte. A partial generation can protect today's laptop changes without yesterday's phone. Check each set's date and ID. Missing sets need an older snapshot; no usable sets means no new recovery point. Reconnect and refresh exports for the next due run. A new complete proof is required before starting automation.
- **Update the second disk** copies the last committed primary snapshot, not live files. The primary continues while the disk is away. After verification, return it offsite and confirm custody in Status. A failed refresh never proves custody. Check the second copy's own oldest data, missing sets and due date.
- Reconnect the original disk at the same path. Check available space and passwords. Never initialise over an inaccessible repository. An interrupted write is reconciled by tag before another snapshot. After three automatic attempts for the same generation, pause and retry primary verification under **Manage backups** or **Resume setup**. A held server check does not stop local captures; it retries on a new primary generation. Set aside an attempt only after checking the cause. This does not repair corruption or delete history. Notices are best effort; check Status after wake, upgrades and disk changes.

## Storage and upgrades

Use dedicated owner-only directories on independent disks. Plan changes require selecting folders again; reselect the original repository locations. Replacing a failed destination or changing its mount path is not a supported remap. Owner-mounted FAT/exFAT is only for encrypted repositories, never the recovery card or passwords. Others with write access could destroy a repository. Use a private, pre-paired NFS or SMB mount per client with a stable server address and restricted access. The worker checks drive identity, filesystem UUID or remote endpoint and repository ID. Unsupported identities, such as a mapper without a single identifiable backing disk, are refused. Different addresses or IDs cannot prove separate hardware or sites: check these yourself.

Use owner-controlled sources, not shared writable groups. Links, special files, hidden configuration and recognised key files block a set. Common desktop metadata such as `.DS_Store` is skipped. Split sets above 100,000 files and folders, 128 nested folders or 32 MiB of relative names. Reserve space locally for staging and a restore plus headroom. Temporary plaintext is on the private home filesystem: use disk encryption. If an interruption leaves a repository locked, wait for any active writers to finish. Consult the Restic documentation before clearing a stale lock, never while a writer may be running. A watcher and unit cleanup remove recorded scratch on interruption; after power loss the next desk access reconciles it. A replaced directory is not deleted. No secure erasure is promised.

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
