# Drive protocol for agents

## Resolve the destination

Use the private Drive folder explicitly identified in the request. Set `FOLDER_ID` to the ID from its URL. Verify parent folders and filenames using Drive metadata. Reading requires original-file downloads and Python. Publishing also requires uploading new files and replacing the existing pointer by file ID. Keep the existing sharing permissions.

Use one writer at a time. Comparing pointer bytes before activation detects an intervening change but is not an atomic lock. Use fresh local staging and readback directories. Preserve the previous publication and its artifacts.

## Load the active publication

1. Locate `instance.current.json` directly in the target folder. Stop if multiple files have that name or the match is ambiguous. Save its original bytes. Read the instance ID, folder ID, publication ID, and revision.
2. Fetch the manifest by its `file_id`. Check its name, size, SHA-256, and Drive parent folder. Fetch the four referenced artifacts by file ID: `database`, `dashboard`, `build`, and `instructions`. Retain the original filenames in an empty local readback directory.
3. Run this command from a trusted compatible checkout or verified runtime.

   ```sh
   python tools/portable_publication.py verify --directory "$READBACK" --folder-id "$FOLDER_ID"
   ```

   The command verifies pointer and manifest agreement, file names, sizes and hashes, database identity and revision, SQLite integrity, and build contents. Check Drive parents and provenance by file ID separately. After verification, extract the runtime to a fresh directory and use that code. Copy the database to a separate working path before writing.

## Prepare a publication

For the initial publication, verify that the pointer is absent. For an update, save the current pointer first. Run `stage` from a clean Git checkout or the unpacked verified runtime. Set `STAGE` to a new directory outside the source tree and `DB` to the validated working database.

```sh
python tools/portable_publication.py stage --db "$DB" --output "$STAGE" --folder-id "$FOLDER_ID"
```

Review `staged.json` for the correct instance, revision, and folder. The dashboard is derived from the bundled SQLite snapshot. If monthly income is incomplete, it displays setup instructions.

## Upload artifacts and activate the pointer

1. Upload the four immutable files under the names in `staged.json`. Download the originals again, compare sizes and SHA-256, and verify Drive parents. Create a local JSON file at `IDS` with exactly the four artifact roles as keys and their actual Drive file IDs as string values.
2. Generate the manifest, upload it under the generated name, and verify its original download. Set `MANIFEST_PATH` to the local file and `MANIFEST_ID` to the uploaded file ID. Then generate the pointer.

   ```sh
   python tools/portable_publication.py manifest --directory "$STAGE" --ids "$IDS"
   python tools/portable_publication.py pointer --manifest "$MANIFEST_PATH" --manifest-id "$MANIFEST_ID"
   ```

3. Immediately before replacing the pointer, check the target folder again. On the first publication the pointer is still absent. For an update, the current pointer bytes must match the saved original. If they differ, stop, preserve the working revision, and investigate the intervening change.
4. Upload `instance.current.json` last. During an update, replace the contents of the existing pointer using its file ID. Download the active publication to a new local directory and run `verify`. Match its publication ID and revision to the intended result. Return the dashboard link from verified Drive metadata.

## Recover or restore

| Situation | Action |
| --- | --- |
| Local build or upload fails before pointer activation | Retain the working revision and resume the failing stage. The previous pointer remains active. |
| Pointer update result is unclear | Fetch the pointer again and verify the referenced publication to determine which state is active. |
| Hash, folder, or revision conflict | Stop. Identify the specific artifact and fetch the original or active pointer again. Use file IDs and verified hashes to resolve ambiguity. |
| Authorized restore | Verify the older manifest and all its artifacts as a complete publication of the same instance. Copy that manifest into a fresh local directory and generate a pointer using its existing Drive ID. Compare the current pointer before replacing it and verify the resulting readback. |

Retain previous manifests and artifacts for recovery. A newly committed local database revision is separate from an active verified Drive publication.
