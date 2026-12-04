from .osutil import hide_child_consoles

# Windows: semua proses anak (ffmpeg, deno) tanpa jendela console yang berkedip
hide_child_consoles()
