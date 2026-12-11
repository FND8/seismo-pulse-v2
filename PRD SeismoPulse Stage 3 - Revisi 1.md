# PRD SeismoPulse Stage 3

Dec 10, 2026 · @yow

Stage 3 mengganti pengambilan keputusan berbasis aturan (FSM) di SeismoPulse dengan model klasifikasi ML yang dilatih dari data sensor nyata. PRD ini mencakup seluruh aspek proyek: hardware dan rangkaian, firmware, data dan model AI, integrasi IoT, dashboard, pengujian, serta pembagian kerja tim. Rangkaian dibangun hanya dari komponen milik tim.

| Atribut | Isi |
| --- | --- |
| Produk | SeismoPulse v3: deteksi dini kerusakan mesin rotasi berbasis ML |
| Tim | Samsul Galaksi Es 26 Ultra Pro Max (4 orang) |
| Target rilis | Pengumpulan study case SIC 8 Stage 3, Dec 11, 2026 |
| Status | Draft v0.2 |
| Acuan | Study Case Guideline Stage 3 SIC 8, laporan SeismoPulse Stage 2 |

## Latar belakang dan masalah

Di Stage 2, status mesin (HEALTHY, WATCH, MAINTENANCE) ditentukan oleh if-else pada ambang tetap di simulator Wokwi. Guideline Stage 3 mensyaratkan output dipicu prediksi model ML, sehingga pendekatan ini tidak lagi memenuhi syarat.

Masalah pengguna tetap sama: ambang absolut memicu alarm palsu karena karakter getaran tiap mesin berbeda, dan degradasi sering terlambat disadari. Model yang belajar dari pola getaran dapat mengenali kondisi tanpa aturan yang ditulis manual.

## Tujuan dan metrik keberhasilan

Metrik utama adalah recall kelas MAINTENANCE, karena miss alert (false negative) adalah kesalahan paling berbahaya. Angka di bawah adalah target tim, bukan syarat guideline, kecuali yang ditandai.

| Tujuan | Metrik | Target |
| --- | --- | --- |
| Dataset nyata dari sensor | Jumlah baris CSV berlabel, jumlah kelas | ≥ 150 baris, 3 kelas (syarat guideline) |
| Model tidak melewatkan bahaya | Recall MAINTENANCE pada test set | ≥ 0,90 |
| Alarm palsu rendah | Precision MAINTENANCE pada test set | ≥ 0,85 |
| Model andal secara umum | Macro F1, akurasi, confusion matrix | Macro F1 ≥ 0,85 |
| Model stabil | Simpangan baku skor antar fold (cv = 5) | ≤ 0,05 |
| Respons real-time | Waktu dari telemetry terkirim sampai aktuator bereaksi | ≤ 3 detik |
| Sistem lolos uji | Skenario uji PASS di hardware nyata | 100% |

Target diuji di hardware nyata dengan tiga uji utama: akurasi live (20 prediksi per kelas pada sesi baru), alarm palsu (tanpa beban selama 5 menit, nol MAINTENANCE), dan waktu respons dari timestamp log.

## Ruang lingkup

**Termasuk:** firmware akuisisi dan logging data, pipeline dataset, training dan evaluasi model scikit-learn, inference real-time lewat MQTT, dashboard Streamlit, AI Assistant LLM (opsional), serta rangkaian prototipe dari komponen yang tersedia.

**Tidak termasuk:** pembelian komponen tambahan, kelas kerusakan lain (dudukan longgar, keausan bearing), analisis FFT dan estimasi sisa umur pakai, penyimpanan database jangka panjang, notifikasi Telegram/email, serta pengujian pada mesin industri sungguhan.

## Pengguna dan user stories

Persona dibawa dari Stage 2: teknisi pemeliharaan di lapangan dan operator ruang kontrol.

| ID | User story |
| --- | --- |
| US-1 | Sebagai teknisi, saya ingin buzzer dan LED menyala saat model memprediksi MAINTENANCE, agar saya segera memeriksa mesin. |
| US-2 | Sebagai operator, saya ingin melihat data sensor, prediksi, dan confidence secara real-time di dashboard, agar tidak perlu ke lokasi mesin. |
| US-3 | Sebagai operator, saya ingin menekan ACK dari dashboard, agar alarm bisa dibisukan dari jauh tanpa menghapus peringatan visual. |
| US-4 | Sebagai operator, saya ingin melihat grafik historis dan mengunduh log CSV, agar tren dan bukti pengujian tersimpan. |
| US-5 | Sebagai operator, saya ingin bertanya "kenapa status MAINTENANCE?" dalam bahasa alami, agar saya paham penyebab dan tindakan yang disarankan. |

## Requirement fungsional

Label diberikan berdasarkan kondisi fisik yang sengaja dibuat (tanpa beban, beban kecil, atau beban berat pada satu bilah), bukan dari ambang FSM. Jika label diambil dari ambang, model hanya meniru if-else.

| ID | Requirement | Story | Prioritas |
| --- | --- | --- | --- |
| FR-1 | Firmware ESP32 menghitung fitur per jendela 256 sampel (sekitar 500 Hz, rata-rata tiap sumbu dikurangi): 12 fitur getaran, yaitu RMS, peak-to-peak, kurtosis, dan crest factor per sumbu X, Y, Z. Suhu dan kelembapan ikut dikirim untuk dashboard, tidak sebagai fitur. Semua dikirim sebagai JSON via MQTT tiap 2 detik | US-2 | Must |
| FR-2 | Logger Python menyimpan telemetri ke CSV berlabel dengan kolom timestamp, session\_id, pwm, dan label; pwm, suhu, dan kelembapan tidak dipakai sebagai fitur | US-4 | Must |
| FR-3 | Notebook training: cleaning (data kosong, duplikat, nilai tidak valid), boxplot fitur per kelas, split per sesi rekaman (StratifiedGroupKFold, cv = 5), modeling, dan evaluation. Decision Tree menjadi baseline dan Random Forest kandidat utama (n\_estimators 50 sampai 100, max\_depth ≈ 8, class\_weight='balanced'). | – | Must |
| FR-4 | Evaluasi menampilkan accuracy, precision, recall, F1, dan confusion matrix, terutama recall dan precision MAINTENANCE; model terbaik disimpan sebagai .pkl | – | Must |
| FR-5 | Service inference subscribe telemetri, menjalankan predict dan predict\_proba, lalu publish status ke topik command | US-1 | Must |
| FR-6 | Dashboard Streamlit: data real-time, prediksi + confidence, minimal 1 grafik historis, mode simulasi tanpa MQTT | US-2 | Must |
| FR-7 | Remote ACK dan restart motor dari dashboard, serta ekspor log CSV | US-3, US-4 | Should |
| FR-8 | Log feedback: prediksi vs label aktual untuk bukti pengujian dan retraining | US-4 | Should |
| FR-9 | AI Assistant LLM (Gemini API atau Ollama) menjelaskan prediksi dari konteks sensor, label, confidence, dan ringkasan histori | US-5 | Could |
| FR-10 | Inference cadangan di ESP32 saat offline: Random Forest kecil atau Decision Tree diekspor ke kode C dengan micromlgen | US-1 | Could |

**Pemilihan model.** Hipotesisnya Random Forest lebih baik karena lebih tahan noise. Random Forest dipakai jika recall MAINTENANCE atau macro F1-nya lebih tinggi dan simpangan antar fold lebih kecil. Jika selisihnya kecil, Decision Tree dipilih karena lebih sederhana.

## Requirement non-fungsional

- **Keandalan:** sistem inti (sensor, model, aktuator, dashboard) tetap berjalan saat LLM atau internet tidak tersedia; MQTT auto-reconnect dipertahankan dari Stage 2.
- **Keamanan:** API key disimpan di `st.secrets` atau `.env`, tidak masuk repositori publik atau laporan.
- **Grounding LLM:** LLM hanya memakai data yang benar-benar tersedia dan menyatakan "data tidak tersedia" bila kosong; tidak mengarang nilai sensor, label, atau confidence.
- **Keselamatan:** ACK hanya membisukan buzzer. Setelah MAINTENANCE, motor tetap mati dan prediksi baru diabaikan sampai operator menahan tombol 2 detik atau menekan Restart di dashboard; LED merah dan LCD tetap selama motor terkunci.
- **Reprodusibilitas:** `random_state` tetap, kode dan dataset di GitHub tim, notebook bisa dijalankan ulang.

## Arsitektur dan alur data

&#91;embedded content: arsitektur SeismoPulse v3 · alur real-time dan alur training\]

ESP32 mengirim fitur ke broker; service inference memprediksi kondisi dan mengirim status balik, yang menyalakan aktuator di ESP32 dan tampil di dashboard. Logger merekam telemetri untuk melatih model; AI Assistant hanya membaca konteks dari dashboard dan tidak memengaruhi aktuator.

**Topik MQTT** (broker HiveMQ, prefiks sic8/samsul/predictive)

| Topik | Arah | Isi pesan (JSON) | QoS |
| --- | --- | --- | --- |
| …/telemetry | ESP32 ke laptop | timestamp, session\_id, pwm, 12 fitur, temp, hum; tiap 2 detik | 0 |
| …/command | Laptop ke ESP32 | status dan confidence, atau ACK / RESTART | 1 |

## Hardware dan rangkaian

Rangkaian dibangun hanya dari komponen yang dimiliki tim, tanpa pembelian tambahan. Motor DC kecil dengan baling-baling menjadi mesin rotasi yang dipantau, digerakkan L298N, dan kondisinya dibuat secara fisik untuk tiap kelas.

**Simulasi kondisi mesin (dasar label)**

| Kelas | Kondisi fisik | Cara membuat |
| --- | --- | --- |
| HEALTHY | Baling-baling seimbang | Tanpa beban tambahan |
| WATCH | Ketidakseimbangan ringan | Beban kecil diselotip di ujung satu bilah |
| MAINTENANCE | Ketidakseimbangan berat | Beban lebih berat di posisi yang sama |

Massa beban dicatat, beban dipasang pada jarak yang sama dari poros, dan dilepas lalu dipasang ulang tiap sesi. Tiap kelas direkam pada minimal 3 level PWM, agar model belajar dari pola getaran, bukan dari kecepatan motor. Target 100 baris per kelas (sekitar 3,5 menit rekaman per kelas pada 2 detik per baris). MPU6050 dipasang kaku pada dudukan motor; DHT22 diletakkan dekat motor; suhu dan kelembapan hanya ditampilkan di dashboard, karena tidak berubah antar kelas dan bisa membuat model mengenali waktu rekaman (data leakage).

**Output yang dipicu prediksi**

| Prediksi | LED | Buzzer | LCD | Motor (L298N) |
| --- | --- | --- | --- | --- |
| HEALTHY | Hijau menyala | Mati | Status + confidence | Berputar |
| WATCH | Merah berkedip | Mati | Status + confidence | Berputar |
| MAINTENANCE | Merah menyala | Bunyi sampai ACK | Status + "ACK?" | Berhenti dan terkunci |

Motor yang diam tidak bergetar, sehingga prediksi berikutnya bisa menjadi HEALTHY dan motor akan menyala lalu berhenti lagi berulang kali. Karena itu, setelah MAINTENANCE motor tetap mati, fitur tidak dikirim, dan status baru diabaikan sampai operator menahan tombol 2 detik atau menekan Restart di dashboard. Fungsi ini menggantikan relay yang diusulkan di Stage 2.

**Pemetaan pin ESP32**

Setiap kelompok komponen memakai pin yang bersebelahan di satu sisi board: motor dan sensor di kiri, I2C dan LED di kanan. Nomor pin fisik mengikuti pinout ESP32 DevKit 38 pin.

| Komponen | GPIO | Pin fisik (sisi) | Catatan |
| --- | --- | --- | --- |
| Rail 3,3 V (MPU6050, DHT22) | 3,3 V | 1 (kiri) | VCC sensor |
| Buzzer | GPIO33 | 8 (kiri) | Aktif HIGH |
| L298N ENA / IN1 / IN2 | GPIO25 / 26 / 27 | 9 / 10 / 11 (kiri) | PWM LEDC, jumper ENA dilepas |
| DHT22 data | GPIO14 | 12 (kiri) | Pull-up bawaan modul |
| Tombol ACK | GPIO13 + GND | 15 + 14 (kiri) | INPUT\_PULLUP, kedua kaki bersebelahan |
| 5 V dari USB | VIN | 19 (kiri) | Ke VCC LCD |
| Rail GND | GND | 38 (kanan) | Satu titik ground bersama |
| I2C SCL / SDA (MPU6050 0x68, LCD 0x27) | GPIO22 / 21 | 36 / 33 (kanan) | Satu bus; pull-up modul LCD dilepas |
| LED hijau / merah | GPIO16 / 4 | 27 / 26 (kanan) | Seri resistor 220 Ω |

&#91;embedded content: skema koneksi ESP32 DevKit 38 pin · komponen per sisi\]

**Aturan wiring agar rapi**

- Warna kabel tetap: merah 5 V, oranye 3,3 V, hitam GND, kuning I2C, biru untuk sinyal GPIO, ungu untuk keluaran motor.
- Rail atas breadboard untuk 3,3 V, rail bawah untuk 5 V, kedua rail GND disambung.
- ESP32 38 pin terlalu lebar untuk satu breadboard; letakkan di sambungan dua breadboard agar kedua baris pin bisa dipakai.
- L298N, baterai, dan motor diletakkan di luar breadboard, jauh dari MPU6050 dan kabel I2C, untuk mengurangi noise.

**Daya**

- 2 baterai 18650 seri (7,4 V nominal, 8,4 V penuh) hanya menyuplai motor lewat input 12 V L298N.
- ESP32 mendapat daya dari USB laptop, yang juga menjadi jalur serial monitor. Pin VIN meneruskan 5 V ke LCD. Regulator 5 V L298N tidak dipakai karena butuh input sekitar 7 V, sedangkan tegangan baterai turun saat motor mulai berputar.
- Semua ground disatukan.
- Kapasitor keramik 104J100 (100 nF) di terminal motor meredam noise sikat motor. Kapasitor elektrolit 22 µF di input L298N dan rail 5 V LCD menahan turunnya tegangan sesaat.
- Pin ESP32 hanya tahan 3,3 V, sehingga dua resistor pull-up di modul I2C LCD dilepas; bus I2C ditarik ke 3,3 V oleh pull-up modul MPU6050.

## Asumsi, risiko, dan dependensi

**Asumsi:** motor DC kecil dengan baling-baling cukup mewakili mesin rotasi, dan ketidakseimbangan akibat beban pada bilah menghasilkan pola getaran yang dapat dibedakan MPU6050.

| Risiko | Dampak | Mitigasi |
| --- | --- | --- |
| Baris berurutan hampir identik, split acak membuat akurasi semu | Model terlihat bagus, gagal di data baru | Split per sesi rekaman, cross-validation |
| Data kelas tidak seimbang | Recall MAINTENANCE rendah | Rekam jumlah sampel seimbang, `class_weight='balanced'` |
| Overfitting | Akurasi 100% di latih, buruk di uji | Batasi `max_depth`, bandingkan skor latih vs uji |
| Broker publik HiveMQ lambat atau putus | Prediksi terlambat | Mode simulasi, auto-reconnect, broker lokal sebagai cadangan |
| Kuota Gemini habis | Assistant tidak menjawab | Fallback ke Ollama atau pesan "assistant tidak tersedia" |
| Model belajar dari kecepatan motor | Prediksi salah saat PWM berubah | Rekam tiap kelas pada 3 level PWM, pwm tidak dipakai sebagai fitur |
| Suhu berbeda antar sesi rekaman (data leakage) | Model mengenali waktu rekaman, bukan kerusakan | Suhu dan kelembapan tidak dipakai sebagai fitur |
| Tegangan baterai turun saat motor mulai berputar | ESP32 reset | ESP32 dari USB laptop, baterai hanya untuk motor, kapasitor 22 µF |
| Pull-up modul LCD menarik I2C ke 5 V | Pin ESP32 rusak | Lepas dua resistor pull-up modul LCD, ukur SDA ≤ 3,3 V |

**Dependensi:** Python 3.10+ (scikit-learn, pandas, paho-mqtt, streamlit, joblib), broker MQTT, API key LLM (hanya jika FR-9 dikerjakan).

## Urutan kerja, pemilik, dan pertanyaan terbuka

Peran tim: Alif (Project Manager), Farrell (Software Engineer), William (AI Engineer), Ilyas (Electrical Engineer). Urutan kerja mengikuti dependensi: data harus ada sebelum model, model sebelum inference.

| Urutan | Workstream | Requirement | Pemilik |
| --- | --- | --- | --- |
| 1 | Setup sensor dan rekaman kondisi fisik per kelas | Pendukung FR-1, FR-2 | Ilyas |
| 2 | Firmware ESP32 dan logger data | FR-1, FR-2 | Farrell |
| 3 | Training dan evaluasi model | FR-3, FR-4 | William |
| 4 | Service inference dan log feedback | FR-5, FR-8 | William, integrasi MQTT oleh Farrell |
| 5 | Dashboard Streamlit dan remote ACK | FR-6, FR-7 | Farrell |
| 6 | AI Assistant LLM | FR-9 | William |
| 7 | Prioritas, koordinasi, pengujian, laporan .docx, video | Semua | Alif, didukung semua anggota |

**Pertanyaan terbuka**

- [ ] Apakah deadline submit tetap 11 Desember 2026, sesuai jadwal onboarding?
- [ ] Berapa massa beban untuk WATCH dan MAINTENANCE, dan apakah buzzer berupa modul dengan transistor?
- [ ] Berapa sesi rekaman per kelas?
- [ ] Apakah LLM dikerjakan sekarang atau ditunda sampai sistem inti lulus uji?

## Sumber

- Struktur PRD: [Atlassian Confluence product requirements template](https://www.atlassian.com/software/confluence/templates/product-requirements-document) dan [panduan PRD Atlassian](https://www.atlassian.com/agile/product-management/requirements)
- Study Case Guideline Stage 3 SIC 8 + LLM; laporan SeismoPulse Stage 2

* Pemilihan model dan fitur: [ESP32 + MPU6050, Random Forest (MDPI Sensors 2025)](https://www.mdpi.com/1424-8220/25/21/6610), [MathWorks: predictive maintenance perangkat berputar dengan ESP32](https://www.mathworks.com/help/matlab/supportpkg/predictive-maintenance-rotating-device-esp32-ML-example.html), [deteksi kerusakan motor: Decision Tree + RMS (MDPI Sensors)](https://mdpi.com/1424-8220/25/3/773), [deteksi imbalance: SVM, KNN, dan pengaruh fitur (MDPI Algorithms)](https://www.mdpi.com/1999-4893/17/10/441)
