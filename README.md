> [!NOTE]
> This project utilizes artificial intelligence (AI) as an assistive tool throughout its development. AI may be used for code generation, debugging, optimization, documentation, and research.
>
> The use of AI does not replace human oversight, decision-making, or responsibility. The maintainer remains responsible for the project's development, direction, and maintenance.
>
> This disclosure is provided in the interest of transparency with users, contributors, and the wider open-source community.

# FlashThemes Importer

A Python and PyQt6 desktop importer for [Wrapper Offline 2.1.0](https://github.com/wrapper-offline/wrapper-offline/tree/v2.1.0). Open a data ZIP from the FlashThemes Export Tool or a single FlashThemes movie ZIP and review the proposed changes before importing.

**Early testing release.** Use a copy of your Wrapper data first. File and database checks cannot guarantee that Flash will render every character, action or scene correctly.

## Download a desktop build

Download the Windows ZIP or Linux tar.gz from [the latest release](https://github.com/GoExport/FlashThemes-Importer/releases/latest). For development builds or optional macOS builds, open [Build desktop apps](https://github.com/GoExport/FlashThemes-Importer/actions/workflows/build.yml), select a successful run and download the artifact for your operating system. Extract the entire archive. On Windows, open `FlashThemes-Importer.exe`. On macOS, open the app bundle. On Linux, run `./FlashThemes-Importer` inside the extracted folder.

These builds include Python and PyQt6. FFmpeg is optional and must be installed separately to convert video props. The builds have no publisher signature or Apple notarization. Windows and Linux build automatically on pushes to main or master, version tags and pull requests. To also build macOS, select **Run workflow** and check **Include macOS build**.

## Windows quick start from source

1. Install 64-bit Python 3.11 or newer with the Windows Python launcher. For MP4 video props, install FFmpeg and make sure the command `ffmpeg` works in your terminal.
2. Extract this repository. Double-click `Start.cmd`. On first use it creates a local virtual environment and installs the dependencies from PyPI.
3. Close Wrapper Offline. Choose the original export ZIP. The app checks `%APPDATA%\wrapper-offline` automatically. To test safely, copy the data folder elsewhere and browse to that copy. Select the directory containing both `_ASSETS` and `_SAVED\database.json`.
4. Optionally select the installed theme store folder ending in `resources\static\store\3a981f5cb2739137`. It should contain `common\theme.xml`. The store is separate from the user data folder. Packaged installations may keep it inside an archive.
5. Click **Scan export**. Review **Movies and starters**, then **Assets and replacements**. Click **Apply choice** after choosing each replacement.
6. Click **Review import** to prepare files in memory and see the report. Cancel to make changes. **Import now** writes files and replaces the database. Allow enough disk space for new assets. Do not open Wrapper or interrupt the process during this step.

For a manual setup, run the following from this folder in a Python virtual environment.

```sh
python -m pip install -r requirements.txt
python main.py
```

## Replacing a missing sound

Select the theme store before scanning, then select the missing sound under **Assets and replacements**. The right-hand search box matches titles and filenames. Filter by source or by type, such as Music or Sound effects. The importer lists installed MP3 and SWF sounds from theme sound folders, including sounds unused by the export. Files without catalog metadata appear under Uncategorized.

For example, if a movie requests `common.rockHigh.mp3`, search for `rock`, choose **Music** and **Theme store**, then select `common.rockMain.mp3` if it is the version you want. You can also browse with **Installed file…**. Choose your scope and click **Apply choice**. Sound suggestions use titles and filenames. They do not verify that recordings are identical. Check playback if the replacement has a different length.

The importer changes the movie's sound reference and keeps the original start, stop, volume and fades. Installed sounds stay in their theme folder.

## Finding unnamed characters

Select a character in **Assets and replacements**. The list and replacement menu show thumbnails when available. Click **Browse characters…** for a larger gallery. Search by name, ID, theme or movie, filter by Wrapper or Export, or check **Pictures only** and **Ready only**. The panel beside the gallery compares the source with your selection.

Double-click a portrait or click **Use selection**, then click **Apply choice** in the main window. The importer tracks characters by ID even when multiple cards say “Untitled”. The gallery uses saved thumbnails and can reuse one from an identical character XML entry. If no matching image exists, the character stays selectable by ID.

## Checking character parts

Select the same theme store folder you use for props. Under it, Wrapper keeps character catalogs in `cc_store/<theme>/cc_theme.xml`. Each scan reads the installed catalogs, matches IDs to body shapes, checks ordinary component state files and looks for clothing libraries such as `cc_store/cc2/GoUpper/191.swf`. Long numeric IDs are accepted when the matching parts are installed.

| Status | Meaning |
| --- | --- |
| ✅ Ready | The selected asset passed the available checks. For characters this includes the referenced parts, default states and states selected by known movie actions and facial expressions. |
| ⚠️ Needs attention | A part, file or pose is missing, the item is unsupported, or the item is held or set to be omitted. |
| ❔ Unverified | The checker could not read the required catalog or the store was left blank. Recheck the store path and rescan. |

The default list only shows warnings. Select **char**, **Ready**, **Unverified** or **All** to see other entries. Search for a part name such as `Shirt` or its ID. The details panel lists the missing parts. Choose a replacement and click **Apply choice** to refresh the results. The importer checks replacement characters against the source poses. A whole-export replacement also applies to the standalone library entry. A movie override affects only that movie. Asterisks identify overrides.

A missing component keeps the character available for review. By default the importer still imports its XML and records a warning. To avoid importing it, choose a replacement, omit the character or hold the movie. Saved thumbnails show the original appearance. The checks do not render SWFs, verify animation behavior, or repair individual pieces of clothing. Rescan after changing the installation.

## Choices and compatibility

- The importer reads movies from `videos/`, starters from `Starters/`, and library items from the character and import indexes and uploads. It uses `originals/` to associate exported character IDs with library IDs where action sequences match. A standalone ZIP opens as a movie.
- **Include unused library assets** also imports unreferenced assets, including those belonging to unchecked movies. Clear it for a dependency-only import. The importer reuses identical media within a scan. Each run allocates fresh IDs, so importing the same backup twice can create duplicates.
- **Remove element** omits the affected XML element and logs the occurrence. This is the default for missing files and unsupported media. Without a local store, the only stock theme flagged as absent is Stickly Business. Other stock references stay unverified. With a store, individual referenced files are checked. The importer never installs theme SWFs.
- **Keep reference** leaves a stock reference intact. **Pending** and **Skip** hold back movies and starters that depend on that item. Skip also excludes the standalone item. The report lists held movies.
- Choose an existing Wrapper asset, an exported asset, a local image, or an installed prop or background of the same kind. For a local image or installed file, click **Apply choice** after browsing. A loaded local image also appears in the library and can be skipped if unused. Original scene placement and timing are preserved. Replacement dimensions may need adjustment.
- **Whole export** is the default. Pick a movie in **Apply to** for an override. An asterisk indicates overrides. Apply the current global choice to that movie to clear its override. Replacements refer directly to the chosen asset, without following further substitutions.
- Normal images and available thumbnails appear side by side. The preview shows the saved image. SWF artwork is never executed or rendered. Where possible the importer displays a descriptive name from the theme manifest.
- Character XML with a leading response byte `0` is cleaned before parsing. The exported compatibility XML is preferred. **Use cleaned original** is available if the source parses. Match the character theme and verify head poses and actions in the editor. Missing custom hair, clothing and other components cannot be recovered from a thumbnail. Movie-only characters may have no thumbnail.
- MP4 video props with a preview are converted to FLV using FFmpeg if installed. Without it, replace them or accept their logged omission. Files containing custom fonts, dashboard pages, screenshots and backup metadata stay in the original ZIP. The importer keeps caption images, replaces editable `ugc.` fonts with Arial and optionally changes all editable text to Arial.
- Only open trusted archives. The importer works locally and holds the selected export data in memory. Large exports can require several gigabytes of RAM. Use the original export as your permanent archive.

## Backup and recovery

Every write creates a `FlashThemes-backup-*` folder inside the chosen data directory. It holds the previous database, a report and a JSON list of new files. Existing asset and movie files are never overwritten. The importer checks the database again before replacing it and removes newly written files on a handled write failure.

To undo a completed import immediately, close Wrapper, back up the current data folder and copy that run's `database.json` over `_SAVED/database.json`. This also rolls back any database edits made after that import. The newly created files can remain unreferenced. If removing them manually, check each path in `created.json` against the backup first. For an interrupted or failed import, that list records intended paths and may include files the importer did not create.

## Development

Pushing a version tag such as `v0.2.0` triggers a GitHub Release after the Windows and Linux builds pass. The workflow verifies both archives and attaches them to the release. Branch pushes, pull requests and manual builds do not publish releases.

Run `python -m unittest -v` for the synthetic test suite. The core reader, planner and writer live in `importer.py`. The desktop interface lives in `main.py`. Format references include Wrapper's [movie model](https://github.com/wrapper-offline/wrapper-offline/blob/v2.1.0/src/main/server/models/movie.ts), [asset model](https://github.com/wrapper-offline/wrapper-offline/blob/v2.1.0/src/main/server/models/asset.ts) and [movie parser](https://github.com/wrapper-offline/wrapper-offline/blob/v2.1.0/src/main/server/utils/movieParser.ts).
