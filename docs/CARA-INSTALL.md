# Cara install Clipper (beta)

Clipper mengubah video YouTube jadi klip vertikal 9:16 siap upload ke TikTok, Reels, dan
Shorts, lengkap dengan subtitle otomatis dan kamera yang mengikuti wajah.

**Butuh:** Mac dengan chip Apple (M1 ke atas, macOS 11+) **atau** PC Windows 10/11 64-bit,
dan API key OpenAI yang sudah ada saldonya.

---

## 1. Pasang aplikasinya
1. Download **Clipper.dmg**, lalu buka file-nya.
2. Seret ikon **Clipper** ke folder **Applications**.

## 2. Buka pertama kali (sekali saja)
Clipper masih beta dan belum terdaftar di Apple. Karena itu, waktu pertama kali dibuka,
macOS akan menampilkan peringatan seperti *"Clipper" Not Opened* atau
*Apple could not verify…*. Ini normal untuk aplikasi yang belum didaftarkan ke Apple.

1. Buka **Clipper** dari folder Applications. Akan muncul peringatan. Klik **Done** atau **OK**.
2. Buka **System Settings**, lalu **Privacy & Security**.
3. Scroll ke bawah sampai bagian **Security**. Di sana ada tulisan
   *"Clipper" was blocked to protect your Mac*. Klik **Open Anyway**.
4. Masukkan password Mac atau pakai Touch ID, lalu klik **Open Anyway** sekali lagi.

Setelah itu Clipper bisa dibuka seperti aplikasi biasa.

> **Cara alternatif lewat Terminal:** buka aplikasi Terminal, paste perintah di bawah, lalu tekan Enter:
> ```
> xattr -cr /Applications/Clipper.app
> ```

### Windows
1. Jalankan **Clipper_…_x64-setup.exe**.
2. Kalau muncul layar biru **"Windows protected your PC"**: klik **More info**, lalu **Run anyway**.
   Ini muncul karena Clipper masih beta dan belum punya sertifikat dari Microsoft.
3. Ikuti langkah installer. Kalau diminta memasang **WebView2**, izinkan (dibutuhkan untuk tampilan aplikasi).
4. Buka **Clipper** dari Start Menu. Hasil klip tersimpan di folder **Videos → Clipper → jobs**.

Kalau antivirus memblokir `clipper-engine.exe`, tambahkan folder instalasi Clipper ke pengecualian
antivirus. Ini false positive yang umum untuk aplikasi berbasis Python.

## 3. Isi API key OpenAI
Clipper memakai OpenAI untuk transkrip audio dan memilih momen terbaik. Biayanya ditagih
langsung ke akun OpenAI-mu. Contohnya, video 45 menit untuk 10 klip biasanya kurang dari
$0.50. Perkiraan biayanya selalu tampil sebelum kamu mulai.

1. Buka https://platform.openai.com/api-keys, login, lalu klik **Create new secret key**.
2. Copy key-nya. Key OpenAI selalu diawali **`sk-`** (biasanya `sk-proj-…`).
3. Isi saldo di https://platform.openai.com/settings/organization/billing. Minimal $5
   sudah cukup untuk banyak video.
4. Di Clipper, klik **Set API Key** di pojok kanan atas, paste key-nya, lalu klik **Simpan**.

Key disimpan di Keychain (Mac) atau Credential Manager (Windows), dan hanya dikirim ke OpenAI.

## 4. Mulai bikin klip
1. Tempel link YouTube, lalu klik **Scan**.
2. Cek rekomendasi jumlah dan durasi klip di panel kanan. Ubah kalau perlu.
3. Pilih layout. Untuk podcast 2 orang, pilih **Split**.
4. Klik tombol untuk mulai. Hasilnya tersimpan di folder **Movies → Clipper → jobs** (Mac) atau **Videos → Clipper → jobs** (Windows).

---

## Kalau ada masalah
| Masalah | Solusi |
|---|---|
| "API key ditolak" | Pastikan key diawali `sk-` dan masih aktif di platform.openai.com |
| "Saldo/kuota OpenAI habis" | Isi billing di platform.openai.com |
| Download gagal | Pastikan videonya publik (bukan private atau members-only), lalu klik **Coba lagi** |
| Tombol **Open Anyway** tidak muncul | Coba buka Clipper sekali dulu, lalu cek lagi di Privacy & Security |

**Gunakan Clipper hanya untuk video milikmu sendiri atau yang sudah kamu dapat izinnya
untuk dipotong dan diunggah ulang.**
