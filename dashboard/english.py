"""Both pages come from one page with Indonesian texts: template.html, render.py and metrics.py.

To change an Indonesian text, edit it there. Then change the same text on the left below, and its English on the right.
A text is looked up with its numbers, months, source codes and distributor names taken out: "31 file" is "{0} file".
"{1:customer|customers}" is the number followed by the word that fits it.
"python -m dashboard" names the texts without English. Data cells are marked translate="no".
"""
import re
from calendar import month_name

from anonymize.anonymize import DISTRIBUTORS

MONTHS = dict(zip(month_name[1:], ("Januari Februari Maret April Mei Juni Juli Agustus September Oktober November "
                                   "Desember").split()))
NAME = rf"(?:D\d\d|{'|'.join(map(re.escape, DISTRIBUTORS))})"
VALUE = re.compile(rf"\b(?:{'|'.join(MONTHS)})\b"
                   rf"|\b{NAME}(?:(?:, | and ){NAME})*\b"
                   r"|(?<![\w.])\d+(?:,\d{3})*(?:\.\d{1,2})?(?!\w|\.\d)(?: (?:billion|million)\b)?")
CODE = r"<(script|style)\b.*?</\2>"
DATA = r'<(\w+)\b[^<>]* translate="no"[^<>]*>.*?</\3>'
TEXT = r'(?<=>)[^<>]+|(?<=aria-label=")[^"]+'

TEXTS = {
    # frame
    "Lewati ke isi": "Skip to content",
    "Langkah": "Steps",
    "Nama, kode, harga, dan tanggal di data ini sudah disamarkan. Tidak ada data asli yang ditampilkan.":
        "Names, codes, prices and dates in this data are disguised. No real data is shown.",
    "Bahasa": "Language",
    "Otomatisasi Pemrosesan Data Sales dari Distributor": "Automated Processing of Distributor Sales Data",
    "Nama, kode, harga, dan tanggal di data ini sudah disamarkan. Tidak ada pelanggan atau distributor asli yang ditampilkan.":
        "Names, codes, prices and dates in this data are disguised. No real customer or distributor is shown.",
    "Distributor melaporkan penjualan dalam format spreadsheet yang berbeda. Urutan pengerjaannya: brief proyek, file mentah, pemrosesan dengan Python, tabel akhir, lalu dashboard yang dibuat dari tabel itu.":
        "Distributors report their sales in different spreadsheet layouts. The work in order: the project brief, the raw files, the Python processing, the final table and the dashboard built on it.",
    "File mentah": "Raw files",
    "Masalah dan tujuan": "Problem and goal",
    "{0} file, dianonimkan": "{0} files, anonymized",
    "Pemrosesan": "Processing",
    "Penggabungan Data": "Combining the data",
    "Tabel akhir": "Final table",
    "{0} baris": "{0} rows",
    "Dibuat oleh Alvito Prasetyo dengan Python.": "Built by Alvito Prasetyo with Python.",
    "Lihat kodenya di GitHub": "View the code on GitHub",
    # brief
    "Brief proyek": "Project brief",
    "Sebuah perusahaan camilan berjualan lewat {0} distributor di seluruh Indonesia. Setiap bulan masing-masing mengirim data penjualan dalam format excel yang berbeda-beda.":
        "A snack company sells through {0} distributors across Indonesia. Every month each one sends in its sales data in a different Excel layout.",
    "Proyek ini mengumpulkan semua file itu menjadi satu tabel yang sudah diperiksa dengan satu perintah, jadi pekerjaan bulanan ini tidak perlu lagi dikerjakan manual.":
        "This project collects those files into one checked table with one command, so the monthly work no longer has to be done by hand.",
    "Masalah": "Problem",
    "{0} file datang dalam berbagai format. Nama kolom, satuan, tanggal, pajak, dan nama produknya berbeda-beda, jadi file-filenya tidak bisa langsung dijumlahkan.":
        "{0} files arrive in many layouts. Column names, units, dates, tax and product names all differ, so the files cannot be added up as they are.",
    "Dampak": "Impact",
    "Setiap file harus dibuka, dirapikan, dan digabung secara manual. Ini berulang tiap minggu dan bulan, rawan salah, dan sulit ditelusuri kembali.":
        "Someone has to open, tidy and combine every file by hand. That repeats every week and month, is easy to get wrong and is hard to trace afterwards.",
    "Tujuan": "Goal",
    "Pekerjaan manual berkurang, pemrosesan data menjadi lebih cepat, aturannya sama setiap bulan, dan hasilnya bisa ditelusuri sampai ke baris mentah.":
        "Less manual work, faster data processing, the same rules every month, and results that can be traced back to the raw row.",
    "Apa yang berubah dalam prosesnya": "What changes in the process",
    "Proses manual dan dengan pipeline": "The process by hand and with the pipeline",
    "Pekerjaan": "Task",
    "Manual": "By hand",
    "Dengan pipeline": "With the pipeline",
    "Menggabungkan file": "Combine files",
    "Salin-tempel dari tiap file": "Copy and paste from each file",
    "Satu perintah membaca semua {0} file": "One command reads all {0} files",
    "Mencocokkan kolom": "Match columns",
    "Mencari kolom yang tepat di tiap format": "Look up the right column in every layout",
    "Satu aturan tertulis per format": "One written rule per layout",
    "Membersihkan baris": "Clean rows",
    "Menghapus judul, total, dan baris kembar dengan mata": "Delete titles, totals and repeated rows by eye",
    "Dibuang menurut aturan, masing-masing dengan alasannya": "Dropped by rule, each with its reason",
    "Produk dan satuan": "Products and units",
    "Mengganti nama produk, mengubah karton dan pak": "Rename products, convert cartons and packs",
    "Dicocokkan dengan daftar produk, diubah ke pcs": "Matched with the product list, converted to pieces",
    "Channel pelanggan": "Customer channel",
    "Mencari di daftar pelanggan satu per satu": "Search the customer list one by one",
    "Diambil dari daftar pelanggan, outlet baru ditandai":
        "Looked up in the customer list, new outlets are marked",
    "Memeriksa total": "Check totals",
    "Membandingkan total secara manual, kalau sempat": "Compare totals by hand, if there is time",
    "Setiap file dibandingkan dengan versi mentahnya tiap kali dijalankan":
        "Every file compared with its raw version on every run",
    "Ruang lingkup dan hasil": "Scope and result",
    "Data sample dari {0} area selama satu bulan, {1} {2}. Penjadwalan otomatis, database, dan upload lewat web tidak termasuk proyek ini.":
        "Sample data from {0} areas for one month, {1} {2}. Automatic scheduling, a database and web upload are outside this project.",
    "{0} file Excel berisi {1} baris, daftar produk, daftar distributor, dan daftar pelanggan.":
        "{0} Excel files with {1} rows, a product list, a distributor list and a customer list.",
    "Output": "Output",
    "Satu tabel penjualan dengan {0} kolom dalam CSV dan Excel per area, laporan kualitas, dan dashboard ini.":
        "One sales table with {0} columns as CSV and Excel per area, a quality report, and this dashboard.",
    "Aturan": "Rules",
    "Baris kembar dihapus. Channel (GT, MTI, NKA, atau SUBDIST) mengikuti daftar pelanggan. Pelanggan yang tidak ada di daftar ditandai sebagai outlet baru.":
        "Repeated rows are removed. The channel (GT, MTI, NKA or SUBDIST) follows the customer list. A customer that is not in the list is marked as a new outlet.",
    "Selesai jika": "Done when",
    "Setiap file cocok dengan versi mentahnya dalam jumlah baris dan nilai, dan setiap baris yang dibuang punya alasan.":
        "Every file matches its raw version in row count and value, and every dropped row has a reason.",
    "{0} dari {1} file cocok. {2} baris mentah menjadi {3} baris penjualan.":
        "{0} of {1} files match. {2} raw rows became {3} sales rows.",
    "Lanjut": "Next",
    "Pertanyaan": "Questions",
    "Berapa yang terjual, oleh siapa, di area, kemasan, dan rasa apa? Berapa outlet yang membeli kemasan {0} g? Distributor mana yang tingkat returnya paling tinggi?":
        "How much was sold, by whom, in which area, pack and flavor? How many outlets buy the {0} g pack? Which distributors have the highest return rates?",
    "Input": "Input",
    "Hasil": "Result",
    # raw files
    "Tidak ada format yang seragam": "No common format",
    "Terlampir adalah contoh baris dari empat file, dengan nomor baris dan huruf kolom aslinya. Semua nama, kode, harga, dan tanggal di sini sudah disamarkan.":
        "These are sample rows from four of the files, with their own row numbers and column letters. All names, codes, prices and dates shown here are disguised.",
    "Pilih file mentah": "Choose a raw file",
    "Dianonimkan": "Anonymized",
    "{0} baris, {1} kolom": "{0} rows, {1} columns",
    **{f"Pratinjau {area}-{{0}}.{end}": f"Preview of {area}-{{0}}.{end}"
       for area in ("balnus", "jateng", "jatim") for end in ("xls", "xlsx")},
    "Toko dan alamat dalam satu sel": "Store and address share one cell",
    "Ada empat baris judul di atas header.": "Four title lines sit above the header.",
    "Setiap kolom kedua kosong. Pratinjau ini tidak menampilkannya.": "Every second column is empty. The preview leaves those out.",
    "Tanggalnya berupa teks, dan nilainya sudah termasuk pajak.": "The date is text, and the amount already includes tax.",
    "Satu header, {0} kolom": "One header, {0} columns",
    "Penjualan dan retur tercampur, dibedakan oleh kata JUAL atau RETUR.": "Sales and returns are mixed, told apart by the word JUAL or RETUR.",
    "Jumlah, isi kemasan, dan satuan ada di kolom terpisah.": "Quantity, pack size and unit sit in separate columns.",
    "Pajak punya kolom sendiri. Di file lain pajak tersembunyi di dalam total.": "Tax has its own column. Other files hide it inside the total.",
    "Header tersebar di tiga baris": "The header is spread over three rows",
    "Tiap kelompok dibuka baris nama produk dan ditutup subtotal.": "A line with the product name opens each group, and a subtotal closes it.",
    "Jumlah muncul tiga kali: dalam pcs, pak, dan karton.": "The quantity appears three times: in pieces, packs and cartons.",
    "Retur ditulis dalam kurung di satu kolom dan dengan minus di kolom lain.": "Returns are written in brackets in one column and with a minus in another.",
    "Retur terlihat seperti penjualan": "Returns look like sales",
    "Jumlah retur juga positif. Hanya TOTAL yang menjadi negatif.": "The quantity is positive on returns too. Only TOTAL turns negative.",
    "Header memakai singkatan seperti NMBRG dan SAT.": "The header has short codes such as NMBRG and SAT.",
    "Satu nama produk memuat dua ukuran: {0} dan 6X20X24GR.": "One product name holds two sizes: {0} and 6X20X24GR.",
    "Baris kuning di {0} adalah satu penjualan yang diikuti di langkah berikutnya. Kolom kosong dan kolom berisi kode panjang tidak ditampilkan di sini.":
        "The yellow row in {0} is one sale. The next steps follow it. Empty columns and columns with long codes are left out here.",
    "Dianonimkan sebelum dipublikasikan": "Anonymized before publishing",
    "File asli tidak pernah keluar dari folder pribadi. Identitas melewati hash satu arah.":
        "The real files never leave a private folder. Identities pass through a one-way hash.",
    "Nama dan alamat": "Names and addresses",
    "Distributor, toko, salesman, dan jalan diganti kata karangan. Toko yang sama selalu mendapat nama fiktif yang sama.":
        "Distributors, stores, salespeople and streets became made-up words. The same store always gets the same fictional name.",
    "Kode": "Code",
    "Kode pelanggan, faktur, dan produk tetap bentuknya, tetapi huruf dan angkanya diganti.":
        "Customer, invoice and product codes keep their shape, with other letters and digits.",
    "Produk": "Product",
    "Merek, rasa, dan berat kemasan diganti kata demi kata.": "Brand, flavors and pack weights were replaced word by word.",
    "Harga": "Prices",
    "Dikalikan faktor tertentu yang berbeda untuk tiap distributor.":
        "Multiplied by a certain factor, a different one for each distributor.",
    "Tanggal dan kota": "Dates and cities",
    "Tanggal digeser beberapa minggu penuh. Kota ditukar antar distributor, dan sebagian outlet dihapus.":
        "Dates moved by whole weeks. Cities were swapped between distributors, and some outlets removed.",
    # processing
    "Pemrosesan Data": "Data processing",
    "Input yang sama selalu menghasilkan tabel yang sama. Kalau pemeriksaan gagal, pipeline mempertahankan tabel sebelumnya dan menyebut file yang bermasalah.":
        "The same input always gives the same table. If a check fails, the pipeline keeps the previous table and names the broken file.",
    "Temukan baris data": "Find the data rows",
    "Setiap format menentukan letak header serta bentuk judul, label bagian, dan total. Judul, total, baris kosong, baris kembar, serta baris dengan jumlah dan nilai nol dibuang dan dicatat alasannya.":
        "Each layout says where its header is and what a title, section label or total looks like. Titles, totals, blank rows, duplicates and rows with zero quantity and value are dropped and listed with a reason.",
    "openpyxl untuk .xlsx dan xlrd untuk .xls": "openpyxl for .xlsx and xlrd for .xls",
    "{0} baris yang dibuang, menurut alasan": "{0} dropped rows, by reason",
    "Alasan": "Reason",
    "Baris": "Rows",
    "Judul dan header": "Titles and headers",
    "Baris kosong": "Blank rows",
    "Baris total": "Total lines",
    "Label bagian": "Section labels",
    "Jumlah dan nilai nol": "Zero quantity and zero value",
    "Menyeragamkan dalam satu format": "Standardize into one format",
    "Satu aturan per format menentukan kolom jumlah, nilai, dan pajak. Sel gabungan dipisah, tanggal teks diubah menjadi tanggal, dan pajak dikeluarkan dari total yang memuatnya.":
        "One rule per layout says which column holds the quantity, the value and the tax. Combined cells are split, text dates become dates, and tax is taken out of totals that include it.",
    "Baris kuning, {0} baris {1}": "The yellow row, {0} row {1}",
    "Bagian": "What",
    "Sebelum": "Before",
    "Sesudah": "After",
    ", dibuat dari nama toko": ", made from the store name",
    "Tanggal": "Date",
    "Nilai": "Value",
    "{0} dengan pajak": "{0} with tax",
    "{0} sebelum pajak, {1} pajak": "{0} before tax, {1} tax",
    "Mengkonversi Sesuai dengan Masterdata Perusahaan": "Convert to the company's master data",
    "Python dan Excel": "Python and Excel",
    "tidak ada di file ini": "none in this file",
    "Jumlah": "Quantity",
    "{0}, tanpa satuan": "{0}, no unit",
    "{0} pcs": "{0} pieces",
    "Memvalidasi Hasilnya dengan Data Mentah": "Validate the result against the raw data",
    "Semua file cocok dengan versi mentahnya dalam jumlah baris dan total nilai. Selisih terbesar {0} rupiah, karena pembulatan.":
        "All files match their raw version in row count and total value. The largest difference is {0} rupiah, from rounding.",
    "pandas untuk perbandingan dan pytest untuk aturannya": "pandas for the comparison and pytest for the rules",
    "Beberapa catatan": "Some notes",
    "File": "Files",
    "Belum terkirim, tetap dihitung": "Not yet delivered, still counted",
    "Harga satuan jauh dari median": "Unit price far from the median",
    "Satuan diubah ke karton, karena harganya harga karton": "Unit changed to carton, because the price is a carton price",
    "Nama salesman kosong": "Missing salesperson name",
    "Tampilkan pemeriksaan tiap file": "Show the check for each file",
    "Pemeriksaan tiap file": "Check for each file",
    "Baris mentah": "Raw rows",
    "Dibuang": "Dropped",
    "Di tabel": "In the table",
    "Cocok": "Matches",
    "Tidak cocok": "Does not match",
    "Catatan": "Note",
    "Baris kembar": "Identical rows",
    "Produk dicocokkan lewat ukuran kemasan dan rasa. Karton dan pak diubah ke pcs memakai daftar produk. Channel diambil dari daftar pelanggan, lewat nomor pelanggan lalu nama toko.":
        "Products are matched by pack size and flavor. Cartons and packs are converted to pieces with the product list. The channel comes from the customer list, by customer number and then by store name.",
    "Pelanggan per channel. Outlet baru belum ada di daftar pelanggan. Di tabel penjualan, channel-nya diisi \"kosong\".":
        "Customers by channel. A new outlet is not in the customer list yet. The sales table marks its channel as \"kosong\" (empty).",
    "Channel": "Channel",
    "Pelanggan": "Customers",
    "Apa arti \"harga satuan jauh dari median\"?": "What does \"unit price far from the median\" mean?",
    "Median adalah harga tengah per pcs dari satu produk di satu file. Baris ditandai kalau harganya lebih dari {0} kali lebih tinggi atau lebih rendah. Penyebab umumnya harga karton tercatat untuk satu pak, atau salah ketik.":
        "The median is the middle price per piece of one product in one file. A row is flagged when its price is more than {0} times higher or lower. Common causes are a carton price booked on one pack, or a typing error.",
    "Baris dengan harga jauh dari median": "Rows with a price far from the median",
    "{0} kali": "{0} times",
    "Rupiah per pcs": "Rupiah per piece",
    "Median": "Median",
    "Selisih": "Difference",
    # final table
    "Hasil Table Final": "The final table",
    "Tabel lengkapnya berisi {0} baris dan {1} kolom, disimpan sebagai CSV dan satu file Excel per area.":
        "The full table has {0} rows and {1} columns. It is saved as CSV and as one Excel file per area.",
    "Data Awal": "Raw data",
    "Data Cleaned": "Cleaned data",
    "dpp, sebelum pajak": "dpp, before tax",
    "Di file mentah": "In the raw files",
    "Dibuang, masing-masing dengan alasan": "Dropped, each with a reason",
    "Di tabel penjualan": "In the sales table",
    "Sample Data": "Sample data",
    "Baris tabel penjualan akhir": "Rows of the final sales table",
    "{0} baris {1}": "{0} row {1}",
    "Penjualan yang sama seperti di langkah {0}. Geser ke samping untuk melihat semua kolom. Nilai dibulatkan dua desimal di sini. {1} menulis 5G, tetapi kemasan 10X20 miliknya terdaftar sebagai {2} g, jadi di tabel tertulis {3} g.":
        "The same sale as in step {0}. Scroll sideways for all columns. Amounts are rounded to two decimals here. {1} writes 5G, but its 10X20 packs are listed as {2} g, so the table says {3} g.",
    "Siapa yang menjual": "Who sold it",
    "Kepada siapa, dan kapan": "To whom, and when",
    "Produk apa": "Which product",
    "Berapa banyak": "How many",
    "qty dan uom sesuai laporan, qty_pcs dalam pcs": "qty and uom as reported, qty_pcs in pieces",
    "Berapa nilainya": "For how much",
    "unit_price, discount, dpp sebelum pajak, vat, net_price. type berisi I untuk penjualan, R untuk retur, B untuk bonus":
        "unit_price, discount, dpp before tax, vat, net_price. type is I for a sale, R for a return, B for a bonus",
    # dashboard
    "Dashboard Penjualan {0} {1}": "Sales dashboard, {0} {1}",
    "Penjualan {0} {1}, setelah retur. Gunakan filter untuk mempersempit hasilnya.":
        "Sales for {0} {1}, after returns. Use the filters to narrow the results.",
    "Semua": "All",
    "Ukuran kemasan": "Pack size",
    "Rasa": "Flavor",
    "Hapus filter": "Clear filters",
    "Omzet": "Revenue",
    "Tercapai": "Target met",
    "Belum tercapai": "Below target",
    "{0}% dari target Rp {1}": "{0}% of the Rp {1} target",
    "Nilai sebelum PPN, setelah retur.": "Value before VAT, after returns.",
    "Pcs terjual": "Pieces sold",
    "Setelah retur, termasuk bonus.": "After returns, bonus included.",
    "Dijual oleh {0} dari {1} distributor": "Sold by {0} of {1} distributors",
    "Outlet aktif": "Active outlets",
    "Outlet dengan minimal satu pembelian": "Outlets with at least one purchase",
    "Penetrasi kemasan {0} g": "{0} g pack penetration",
    "Target {0}%": "Target {0}%",
    "{0} dari {1} outlet aktif membelinya": "{0} of {1} active outlets bought it",
    "Omzet dibanding target, per area": "Revenue against target, by area",
    "Garis di tiap batang adalah targetnya. Bandingkan tiap area hanya dengan targetnya sendiri, karena nilainya disamarkan.":
        "The line on each bar is the target. Read each area against its own target only, because the amounts are disguised.",
    "{0} distributor teratas menurut pcs": "Top {0} distributors by pieces",
    "Setelah retur. Kolom terakhir adalah porsi dari semua pcs, bukan hanya dari lima ini.":
        "After returns. The last column is the share of all pieces, not only of these five.",
    "Distributor, batang, pcs, porsi": "Distributor, bar, pieces, share",
    "Pcs per area": "Pieces by area",
    "Kontribusi channel": "Channel contribution",
    "Porsi pcs setelah retur. Outlet baru belum punya channel.":
        "Share of pieces after returns. New outlets have no channel yet.",
    "Channel, batang, pcs, porsi": "Channel, bar, pieces, share",
    "Outlet baru": "New outlets",
    "Outlet yang belum ada di daftar pelanggan.": "Outlets that are not in the customer list yet.",
    "Outlet": "Outlets",
    "Semua area": "All areas",
    "Area, batang, pcs, porsi": "Area, bar, pieces, share",
    "Pcs per ukuran kemasan": "Pieces by pack size",
    "Kemasan terkecil dulu. Saset {0}&nbsp;g dan kantong {1}&nbsp;kg sama-sama dihitung satu pcs.":
        "Smallest pack first. A {0}&nbsp;g sachet and a {1}&nbsp;kg bag both count as one piece.",
    "Ukuran kemasan, batang, pcs, porsi": "Pack size, bar, pieces, share",
    "Pcs per rasa": "Pieces by flavor",
    "Rasa, batang, pcs, porsi": "Flavor, bar, pieces, share",
    "Retur": "Returns",
    "Rincian jumlah pcs": "How the pieces add up",
    "Terjual": "Sold",
    "Diretur": "Returned",
    "Diberikan sebagai bonus": "Given as bonus",
    "Setelah retur": "After returns",
    "Porsi pcs terjual yang diretur": "Share of sold pieces that came back",
    "Persentase retur adalah pcs diretur dibagi pcs terjual, tanpa distributor yang filenya tidak punya baris retur.":
        "Return percentages are pieces returned divided by pieces sold. They leave out distributors whose files have no return rows.",
    "Bagaimana rincian omzet satu distributor?": "How does one distributor's revenue add up?",
    "Pilih satu distributor di filter untuk melihat penjualan, retur, PPN, dan produk terlarisnya.":
        "Choose a distributor in the filters to see its sales, returns, VAT and best-selling products.",
    "Distributor mana yang tingkat returnya paling tinggi?": "Which distributors have the highest return rates?",
    "{0} distributor dengan porsi retur tertinggi. Batang terpanjang adalah porsi tertinggi, bukan {1}%.":
        "The {0} distributors with the highest share of sold pieces returned. The longest bar is the highest rate, not {1}%.",
    "Tingkat retur keseluruhan, untuk distributor yang mencatat retur:": "Overall return rate, for distributors that record returns:",
    "Porsi retur": "Share returned",
    "Pcs": "Pieces",
    "tidak tercatat": "not recorded",
    "{0}: tidak ada retur yang tercatat.": "{0}: no returns recorded.",
    "Rasa apa yang paling laku di tiap ukuran kemasan?": "Which flavor sells most in each pack size?",
    "\"Dijual oleh\" menghitung jumlah distributor.": "\"Sold by\" counts distributors.",
    "Porsi di ukuran ini": "Share of the pack size",
    "Pcs setelah retur": "Pieces after returns",
    "Dijual oleh": "Sold by",
    "Tidak ada penjualan yang cocok dengan filter ini": "No sales match these filters",
    # one distributor
    "{0} baris, {1} pelanggan, {2} salesman.": "{0:row|rows}, {1:customer|customers}, {2:salesperson|salespeople}.",
    "Semua kemasan dan rasa. Nilai sebelum PPN (DPP) dan sesudahnya. Nilai ini dikalikan faktor rahasia, jadi jangan dibandingkan dengan distributor lain. Dibulatkan ke rupiah penuh.":
        "All packs and flavors. Value before VAT (DPP) and after. These amounts are scaled by a secret factor. Do not compare them with another distributor's. Rounded to whole rupiah.",
    "Bersih sebelum PPN": "Net before VAT",
    "PPN": "VAT",
    "Bersih dengan PPN": "Net with VAT",
    "Produk terlaris, dalam pcs setelah retur.": "Best-selling products, in pieces after returns.",
    "Semua produk, setelah retur": "All products, after returns",
    "Pcs diretur": "Pieces returned",
    "Diskon": "Discount",
    "{0}% dari harga sebelum diskon": "{0}% of the price before discount",
    "{0}% dari pcs terjual": "{0}% of pieces sold",
    "&lt;{0}% dari harga sebelum diskon": "&lt;{0}% of the price before discount",
    "&lt;{0}% dari pcs terjual": "&lt;{0}% of pieces sold",
    "Harga dianggap sudah termasuk PPN {0}%. File sumbernya tidak punya kolom yang memastikannya.":
        "Prices are assumed to include {0}% VAT. The source file has no column that confirms it.",
    "File ini tidak punya kode pelanggan, jadi pelanggan dikenali dari nama toko. Toko dengan nama sama dihitung satu.":
        "The file has no customer code, so customers are identified by store name. Stores that share a name count as one.",
    "{0} baris belum terkirim atau dibatalkan. Semuanya tetap dihitung sebagai penjualan.":
        "{0} rows were not yet delivered or were cancelled. They are counted as sales.",
}

# texts the page script writes: say("...", values)
SCRIPT = {
    "id-ID": "en-US",
    "miliar": "billion",
    "juta": "million",
    "dan": "and",
    "tidak tercatat": TEXTS["tidak tercatat"],
    "Tercapai": TEXTS["Tercapai"],
    "Belum tercapai": TEXTS["Belum tercapai"],
    "Menampilkan semua data.": "Showing all data.",
    "Menampilkan {0}.": "Showing {0}.",
    "Tidak ada data untuk {0}.": "Nothing for {0}.",
    "{0}: tidak ada penjualan atau retur seperti ini di file. Coba rasa atau ukuran kemasan lain.":
        "{0}: the files hold no such sale or return. Try another flavor or pack size.",
    "{0} dari target Rp {1} miliar": "{0} of the Rp {1} billion target",
    "{0} dari target {2} Rp {1} miliar": "{0} of the Rp {1} billion {2} target",
    "{0} dari {1} outlet aktif membelinya": TEXTS["{0} dari {1} outlet aktif membelinya"],
    "{0} dari {1} outlet aktif membelinya dengan rasa {2}": "{0} of {1} active outlets bought it in {2}",
    # labels the style adds on a phone
    "Dijual oleh ": "Sold by ",
    "Diretur: ": "Returned: ",
    " pcs": " pieces",
    "Hanya dari {0}": "From {0} alone",
    "Dijual oleh {0} dari {1} distributor": TEXTS["Dijual oleh {0} dari {1} distributor"],
    "{0}: tidak ada retur yang tercatat.": TEXTS["{0}: tidak ada retur yang tercatat."],
}

# texts that are the same in both languages
SAME = set("""English|Bahasa Indonesia|Dashboard|Tools|Python|Total|Distributor|Area|Balnus|Jateng|Jatim|Tgl Faktur|Nama Pelanggan|Keterangan Barang|Jumlah
date|product_name|vat|GT|MTI|NKA|SUBDIST|area, distributor, city, sales_district, salesman_name|customer_number, channel, date, year, month
product_code, product_name, packaging, weight_gram, flavor""".replace("\n", "|").split("|"))


def _local(match):
    """One number, month or list of distributors the Indonesian way."""
    text = match[0]
    if text in MONTHS:
        return MONTHS[text]
    if not text[0].isdigit():
        return text.replace(" and ", " dan ")
    return text.translate(str.maketrans(",.", ".,")).replace("billion", "miliar").replace("million", "juta")


def indonesian(page: str) -> str:
    """The rendered page with its numbers and months in Indonesian. The texts already are."""
    return re.sub(f"({CODE})|{TEXT}", lambda m: m[0] if m[1] else VALUE.sub(_local, m[0]), page, flags=re.S)


def _translate(page, missing):
    def look_up(text, texts):
        if text not in texts:
            missing.add(text)
        return texts.get(text, text)

    def swap(match):
        if match[2]:
            return re.sub(r'(?:(?<=\bsay\(")|(?<=content: "))[^"]+', lambda m: look_up(m[0], SCRIPT), match[0])
        text = match[0].strip()
        if match[1] or not text:
            return match[0]
        values = []

        def take(m):
            values.append(m[0])
            return f"{{{len(values) - 1}}}"

        def fill(m):
            value = values[int(m[1])]
            return f"{value} {m[2] if value == '1' else m[3]}" if m[2] else value

        done = re.sub(r"\{(\d)(?::(\w+)\|(\w+))?\}", fill, look_up(VALUE.sub(take, text), TEXTS))
        return match[0].replace(text, done)

    return re.sub(f"({CODE}|{DATA})|{TEXT}", swap, page, flags=re.S)


def english(page: str) -> str:
    """The rendered page in English. A text without English stays Indonesian, see untranslated."""
    return (_translate(page, set()).replace('<html lang="id">', '<html lang="en">')
            .replace('href="id.html" aria-current="true"', 'href="id.html"')
            .replace('href="index.html"', 'href="index.html" aria-current="true"'))


def untranslated(page: str, flavors) -> list:
    """Texts of the page that have no English yet, with their numbers as {0}."""
    missing = set()
    _translate(page, missing)
    flavors = "|".join(re.escape(f.capitalize()) for f in flavors)
    data = re.compile(rf"(?:{flavors})?(?: ?(?:{{\d}}|\d+) k?g)?|{{\d}},? ?(?:Balnus|Jateng|Jatim)?|(?:- )?Rp {{\d}}|&lt;{{\d}}%|[^a-z]*|\w+-{{\d}}\.xlsx?")
    return sorted(t for t in missing - SAME if not data.fullmatch(t))
