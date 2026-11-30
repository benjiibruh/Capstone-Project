# LocalMind

I built LocalMind to organize documents and images on a Windows PC. I use a local AI model to suggest categories, then ask the user to review and approve each file change.

## Run the application

1. Copy or extract the entire LocalMind folder to a permanent location on a 64-bit Windows PC.
2. Open `dist/LocalMind.exe`. I start the included local AI helper automatically. Python and a separate Ollama installation are not needed when the included runtime is present.
3. To add a desktop shortcut, run `Create_Desktop_Shortcut.cmd` after choosing the permanent location.

Keep `dist`, `runtime`, and `licenses` together in this folder. The model is included, so normal file analysis does not need an internet connection. The first model load can take longer than later scans. I tested the application on Windows 11; another PC's hardware can affect loading and analysis time.

## Organize files

1. Choose a local folder. Include subfolders if needed.
2. Select **Find suggestions**. Scanning does not move or rename files.
3. Read the complete current and proposed paths. Edit or dismiss suggestions as needed, then tick **Apply?** for the changes to keep.
4. Select **Review selected changes**, check the final paths, and approve the changes.

I support TXT, DOCX, PDF, JPG, JPEG, and PNG files. For images, I use filenames and file details rather than image recognition. Recognized course filenames can suggest School without the AI. If analysis fails, I show files for manual review or use the optional simple-rule fallback from Settings.

## History and settings

I record file changes in History. Eligible unchanged moves, including moves with a rename, can be undone. Rename-only actions cannot be undone here. I check file contents before and after a move and do not overwrite an existing destination. Interrupted actions and failed integrity checks need a recorded review before more files can be moved.

Settings provides **Start / retry local AI**, category folders, and the optional rule fallback. I save settings and history separately for each Windows user in `%LOCALAPPDATA%/localmind`. I do not save extracted document text or model prompts. History records changes; it is not a backup of file contents.

## Application files

- `dist/LocalMind.exe`: the Windows application.
- `runtime/ollama` and `runtime/models`: the local AI helper and downloaded model.
- `licenses`: the included dependency license notices. Other runtime notices remain beside their libraries.
- `localmind` and `desktop_entry.py`: my editable application source.
- `requirements.txt`, `requirements-build.txt`, `setup.ps1`, `run.ps1`, and `build_exe.ps1`: my source setup, launch, and rebuild files.
- `Create_Desktop_Shortcut.cmd` and `Create_Desktop_Shortcut.ps1`: the optional shortcut setup.

## Run or rebuild from source

For source development, install Python 3.14, open PowerShell in this folder, and run:

```powershell
.\setup.ps1
.\run.ps1
```

To rebuild the executable after changing the source, run:

```powershell
.\build_exe.ps1
```

Source setup downloads the pinned Python packages and needs an internet connection. Running the included executable does not need source setup.

## Verification and limits

I checked scanning, editing, approval, move/rename, history, undo, cancellation, local AI startup, and recovery using disposable files. The cleanup passed 45 automated tests; one symlink test was skipped because Windows did not grant the required privilege. Formal accuracy and performance acceptance testing remains separate. An active parser, model request, or file operation finishes before cancellation stops the remaining work.
