# Panduan Setup `repo-analytics` (5 Langkah, ±3 Menit)

Repo ini menyimpan histori traffic GitHub secara **lifetime (permanen)** tanpa pernah menghitung ganda, lalu merender dashboard interaktif Liquid Glass dan kartu SVG otomatis untuk `README.md`.

## 1. Buat Repo Publik Baru di GitHub

1. Buka <https://github.com/new>
2. **Repository name**: `repo-analytics`
3. **Visibility**: `Public` (supaya GitHub Pages gratis & kartu SVG bisa tampil di `README.md`)
4. **Jangan** centang README / `.gitignore` / License (biarkan kosong).
5. Klik **Create repository**.

## 2. Buat Fine-grained PAT (Super Aman & Minimal)

1. Buka **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
   - Link cepat: <https://github.com/settings/personal-access-tokens/new>
2. **Token name**: `repo-analytics-traffic-read`
3. **Expiration**: pilih sesuai preferensi (maksimal 1 tahun; nanti tinggal *regenerate* jika expired).
4. **Repository access**: pilih **Only select repositories** → pilih `Sarashinaa/NotDynamicIsland`.
5. Di **Repository permissions**:
   - **Administration**: `Read-only` (wajib untuk endpoint `/traffic/*`)
   - *(Metadata: Read-only otomatis ikut terpilih)*
   - Biarkan semua izin lain `No access`.
6. Klik **Generate token** dan **copy** token tersebut (hanya tampil sekali).

## 3. Simpan Secret & Aktifkan GitHub Pages

Di halaman repo `Sarashinaa/repo-analytics`:

1. Masuk ke **Settings → Secrets and variables → Actions → New repository secret**.
   - **Name**: `TRAFFIC_TOKEN`
   - **Secret**: paste token dari Langkah 2 → klik **Add secret**.
2. Masuk ke **Settings → Pages**.
   - Di **Build and deployment → Source**, pilih **GitHub Actions**.

## 4. Push Repo Lokal ke GitHub

Jalankan dari terminal PowerShell:

```powershell
cd path\ke\repo-analytics
git remote add origin https://github.com/Sarashinaa/repo-analytics.git
git push -u origin main
```

## 5. Jalankan Workflow Pertama Kali & Verifikasi

1. Buka tab **Actions** di repo `Sarashinaa/repo-analytics`.
2. Pilih workflow **Collect Lifetime Traffic & Deploy Dashboard** → klik **Run workflow** → **Run workflow**.
3. Tunggu sampai kedua job (`Fetch, Archive & Build Assets` dan `Deploy to GitHub Pages`) hijau.
4. Cek bahwa URL berikut sudah live:
   - Dashboard: `https://sarashinaa.github.io/repo-analytics/?repo=NotDynamicIsland`
   - Kartu Dark SVG: `https://sarashinaa.github.io/repo-analytics/cards/NotDynamicIsland-dark.svg`
   - Kartu Light SVG: `https://sarashinaa.github.io/repo-analytics/cards/NotDynamicIsland-light.svg`
   - Badge JSON: `https://sarashinaa.github.io/repo-analytics/badges/NotDynamicIsland-views.json`
5. Setelah semua URL di atas tampil normal, baru commit & push perubahan `README.md` di repo `NotDynamicIsland` supaya gambar & badge langsung muncul mulus!

---

## Menambah Repo Lain Nanti

1. Tambahkan repo baru tersebut di token `repo-analytics-traffic-read` (**Only select repositories**).
2. Tambahkan 1 objek baru di array `repos` pada `config.json`:
   ```json
   {
     "repo": "Sarashinaa/NamaRepoBaru",
     "slug": "NamaRepoBaru",
     "display_name": "NamaRepoBaru",
     "accent": "#30D158"
   }
   ```
3. Push & jalankan workflow — dropdown **repo switcher** di dashboard akan muncul otomatis.

## Catatan Akurasi Lifetime

- GitHub API hanya mengembalikan data harian `views` dan `clones` untuk **14 hari terakhir**.
- Collector ini melakukan upsert per tanggal UTC menggunakan `max(data_lama, data_baru)` — **tidak pernah menjumlahkan** total 14 hari bergulir atau run berulang di hari yang sama.
- `Daily Unique Views` adalah jumlah unik per hari yang terakumulasi selama arsip berjalan, sedangkan angka `14d exact` adalah total unik lintas-hari resmi dari GitHub API untuk 14 hari terakhir.
- `Top Referrers` dan `Popular Paths` dari GitHub berupa agregat 14 hari yang tumpang tindih, sehingga arsip menyimpan nilai puncak (`Peak 14D`) dan jumlah hari kemunculan (`Days Seen`) tanpa pernah menjumlahkan ulang antar hari.
