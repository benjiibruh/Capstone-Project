LocalMind
I built LocalMind to organize documents and images on Windows using a local AI model. Users review and approve changes before files are moved or renamed.
Setup
Install Python 3.14 and Ollama, then run:
ollama pull qwen2.5:1.5b
.\setup.ps1
.\run.ps1
Use
1. Choose a folder and select Find suggestions.
2. Review or edit the suggested categories and destinations.
3. Select the changes you want and approve them.
4. Use History to view results or undo eligible moves.
Supported files: TXT, DOCX, PDF, JPG, JPEG, and PNG. Images are categorized using filenames and metadata.
Build
.\build_exe.ps1
The executable is created in dist. The executable and AI runtime/model files are excluded from this repository because of their size.
