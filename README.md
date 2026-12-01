# Montage Vidéo Automatique

Montage assisté des rediffusions OBS sous Windows.

## Installation

1. Dézippe Montage Vidéo Automatique dans un dossier accessible en écriture.
2. Installe Python 3.11 ou 3.12 en 64 bits, avec Tcl/Tk et le lanceur Python. https://www.python.org/downloads/windows/
3. Installe une distribution Windows de FFmpeg avec `libx264` et `libass`. Ajoute son dossier `bin` au PATH. Dans une nouvelle fenêtre de terminal, `ffmpeg -version` et `ffprobe -version` doivent fonctionner. https://ffmpeg.org/download.html
4. Lance `Lancer-MontageVideo.bat`. Au premier lancement, le script installe Faster-Whisper. À la première analyse, Faster-Whisper télécharge le modèle multilingue **base**. Ces deux opérations demandent Internet.

L’application lit le fichier OBS sur le disque. Les exports vont dans un nouveau dossier Montage Vidéo Automatique à l’endroit choisi.

## Premier essai

Tu peux utiliser `exemples/extrait-test.mkv` pour vérifier l’installation avant d’ouvrir ta rediff. Cet extrait synthétique de neuf secondes contient un fond vidéo, une piste de tonalité et une piste micro avec une phrase en anglais.

1. Ouvre un MKV ou MP4 OBS. L’analyse se limite aux 60 premières secondes par défaut. Change le début si l’intro est silencieuse.
2. Choisis la piste micro dans **Voix à transcrire**. Pour **Audio de l’export**, choisis le mix OBS s’il contient déjà la voix. Si le jeu et la voix sont séparés, choisis la piste jeu et coche **Ajouter la voix au mix**. Le jeu est alors atténué de 9 dB.
3. Clique sur **Analyser**. Les propositions restent dans l’ordre du live. Le score favorise les prises de parole continues, les réactions et certains mots-clés comme « boss », « drop » et « PvP ». Les silences de la piste voix contribuent à découper les groupes de répliques.
4. Sélectionne une proposition et clique sur **Voir l’extrait** pour l’ouvrir dans le lecteur Windows. Utilise **Garder / retirer** pour valider un ou plusieurs passages. Tu peux modifier les bornes ou ajouter un passage manuellement.
5. Exporte une vidéo YouTube en 1920 × 1080 ou des Shorts en 1080 × 1920, un par segment validé. Les Shorts sont limités à 60 secondes dans cette version. Ils gardent le cadrage complet du jeu sur un fond flouté et incrustent les sous-titres disponibles dans l’intervalle. La transcription de la zone analysée est aussi exportée en SRT, avec les temps de la source.

Pour une rediff complète, saisis **0** comme durée du test et **0** comme début. L’analyse s’appuie sur la voix. Ajoute manuellement les moments de gameplay sans commentaire que tu veux conserver. Pour sous-titrer un ajout manuel, il faut que l’intervalle ait été analysé et contienne de la parole reconnue.

La transcription essaie CUDA si CTranslate2 détecte un GPU NVIDIA compatible. Pour Faster-Whisper, les bibliothèques nécessaires sont indiquées dans sa documentation. L’export teste NVENC, Quick Sync et AMF selon les encodeurs disponibles. Si l’accélération échoue, l’application reprend sur CPU. https://github.com/SYSTRAN/faster-whisper#gpu
