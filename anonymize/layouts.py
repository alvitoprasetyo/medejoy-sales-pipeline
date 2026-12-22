"""Column layouts of the raw files: where the header is and what each column holds.

Columns without a role are blanked. Nothing here identifies a distributor.
"""
import re
from dataclasses import dataclass, field

REPORT = "Laporan Penjualan"


class LayoutError(Exception):
    """The message holds column numbers only, never cell content."""

    def __init__(self, col):
        super().__init__(f"judul kolom {col} tidak cocok" if col is not None else "baris judul tidak ada")


@dataclass(frozen=True)
class Layout:
    header_row: int | None
    header: tuple  # None = no title, "?" = not checked
    roles: dict  # column -> role, or a pattern such as "{cust} - {name}"
    data_col: int  # filled on every data row
    date_col: int = 0  # invoice date
    titles: dict = field(default_factory=dict)  # (row relative to header, column) -> public text
    total_cols: tuple = ()
    ffill: tuple = ()
    section_col: int | None = None
    principal_col: int | None = None
    alt: tuple | None = None  # (marker column, roles used when that column is blank)
    out: str = "xlsx"
    sheet: str = "Sheet1"
    months: str = "id"

    ROLES = frozenset("cust name addr person code invoice pcode product word date money num disc principal".split())

    @staticmethod
    def fields(role):
        return re.findall(r"{(\w+)}", role) or [role]


def find_headers(layout, rows):
    """Return the position of every header row; the first one must match exactly."""
    if layout.header_row is None:
        return []
    if len(rows) <= layout.header_row:
        raise LayoutError(None)
    first = rows[layout.header_row]
    for col, want in enumerate(layout.header):
        if not _same(want, first[col] if col < len(first) else None):
            raise LayoutError(col)
    return [i for i in range(layout.header_row, len(rows))
            if len(rows[i]) >= len(layout.header) and all(map(_same, layout.header, rows[i]))]


def _same(want, got):
    return want == "?" or (want or "").strip() == ("" if got is None else str(got)).strip()


def _roles(text, extra=()):
    """Parse "0 date, 3-5 7 money" into {0: "date", 3: "money", ...}."""
    out = dict(extra)
    for part in text.split(","):
        *cols, role = part.split()
        for c in cols:
            a, _, b = c.partition("-")
            out.update(dict.fromkeys(range(int(a), int(b or a) + 1), role))
    return out


def _header(text):
    return tuple(t or None for t in text.split("|"))


LAYOUTS = {}

# Penjualan harian, header di baris 7, sel faktur hanya diisi sekali
LAYOUTS["L01"] = Layout(
    6, _header(
        "|||||||||SO||TGL FAKTUR|NO FAKTUR|NO PAJAK|KODE CUST|CUSTOMER|LOKASI|ALAMAT|SALES|KODE "
        "BARANG|NAMA BARANG|JUMLAH|HARGA|DISKON|TOTAL||Grandtotal||"),
    _roles(
        "11 date, 12 invoice, 14 cust, 15 name, 17 addr, 18 person, 19 pcode, 20 product, 21 num,"
        " 22-24 26 money"),
    data_col=19, date_col=11, ffill=(11, 12, 14, 15, 17, 18), total_cols=(24, 26),
    titles={(-5, 0): "{distributor}", (-2, 9): REPORT, (-1, 9): "{period}"})

# 42 kolom; judul kolom 0 tidak diperiksa dan diganti judul umum
LAYOUTS["L02"] = Layout(
    0, _header(
        "?|BULAN|TRANSAKSI|NO FAKTUR|KODE PRIN|NAMA PRINCIPAL|TGL KIRIM|TGL NOTA|TGL JT|KODE "
        "CUST|CUSTOMER NAME|MARKET|ALAMAT|KECAMATAN|KAB/KOTA|KODEPOS|SALES|NAMA SALES|KETERANGAN|"
        "KODE INV|LOKASI|INVENTORY |KEMASAN|QTY|SATUAN|Qty in PCS|QTY IN CTN|PRICE|Value Bruto|"
        "Pot Rp|Disc1|Rp Disc1|Disc2|Rp Disc2|Disc3|Rp Disc3|Cash Disc|RP cash disc|Total  Disc|"
        "Neto -PPN|PPN|netto + ppn"),
    _roles(
        "2 word, 3 invoice, 7 date, 9 cust, 10 name, 12 addr, 17 person, 19 pcode, 21 product, "
        "22 23 25 26 num, 24 word, 30 32 34 36 num, 27-29 31 33 35 37-41 money"),
    data_col=19, date_col=7, titles={(0, 0): "DISTRIBUTOR"})

# Pivot nota, 17 kolom
LAYOUTS["L03"] = Layout(
    0, _header(
        "CABANG|PRINCIPAL|TANGGAL|CHANNEL|NOMORNOTA|NAMACUSTOMER|ALAMATCUSTOMER|NAMASALESMAN|"
        "KODEPRODUK|NAMAPRODUK|PACKAGING|QTYSOLD|Sum of QTYSOLDPCS|Sum of LINEDISCOUNT1|Sum of "
        "LINEDISCOUNT2|Sum of DPP|Sum of NETAMOUNT"),
    _roles(
        "2 date, 4 invoice, 5 name, 6 addr, 7 person, 8 pcode, 9 10 product, 11 12 num, 13-16 "
        "money"),
    data_col=8, date_col=2, total_cols=(12, 13, 14, 15, 16))

# 13 kolom, diskon campuran persen dan rupiah
LAYOUTS["L04"] = Layout(
    0, _header(
        "No.|Nomor|Tanggal|Kode Pelanggan|Nama Pelanggan|Sales|Kode|Nama Barang|Qty||Harga|Disc|"
        "Net+PPN"),
    _roles(
        "0 num, 1 invoice, 2 date, 3 cust, 4 name, 5 person, 6 pcode, 7 product, 8 num, 9 word, "
        "10 money, 11 disc, 12 money"),
    data_col=6, date_col=2, total_cols=(10, 12))

# 72 kolom
LAYOUTS["L05"] = Layout(
    0, _header(
        "DISTRIBUTOR|CABANG|TIPETRANS|DIVISI|PRINCIPAL|PRODUCTGROUP1|PRODUCTGROUP2|PRODUCTGROUP3|"
        "BRAND|KODEPRODUK|KODEVARIAN|KODEPRODUKPRINCIPAL|NAMAPRODUK|PACKAGING|PRODUCTCLASS|"
        "KODECUSTOMER|NAMACUSTOMER|ALAMATCUSTOMER|AREA|SUBAREA|CHANNEL|SUBCHANNEL|CUSTOMERGROUP|"
        "KEYACCOUNT|KODESALESMAN|NAMASALESMAN|KODESALESCO|NAMASALESCO|KODESPV|NAMASPV|"
        "TAHUN-BULAN|BULAN|TANGGAL|WEEKNO|NOMORNOTA|SALESMETHOD|SELLINGTYPE|QTYSOLD|KARTONUTUH|"
        "QTYSOLDPCS|FREEGOODPCS|TONNAGE|VOLUME(LTR)|GROSSAMOUNT|LINEDISCOUNT1|LINEDISCOUNT2|"
        "LINEDISCOUNT3|LINEDISCOUNT4|LINEDISCOUNT5|TOTALLINEDISCOUNT|DISCOUNTNOTA1|DISCOUNTNOTA2|"
        "DISCOUNTNOTA3|TOTALDISCOUNTNOTA|DPP|PPN|PPNBM|TAX3|NETAMOUNT|WAREHOUSE|CUSTOMERPO|"
        "CUSTOMERJOINDATE|NOFAKTURPAJAK|TGLFAKTURPAJAK|NOMORFAKTURPROFORMA|TGLFAKTURPROFORMA|"
        "COGS|Case Weight(Kg)|tslQtySoldNFG|tslConvPcsToCtn|tslTonnageSoldFG|End"),
    _roles(
        "2 word, 9 11 pcode, 12 product, 13 num, 15 cust, 16 name, 17 addr, 24 code, 25 person, "
        "32 date, 34 invoice, 37-40 num, 43-55 58 money"),
    data_col=9, date_col=32)

# Cetakan dengan sel gabungan (beberapa nilai dalam satu sel)
LAYOUTS["L06"] = Layout(
    11, _header(
        "||No.|Invoice||||Pelanggan|Sales|Barang|Qty||||UOM|Harga|Disc|Net+PPN|||Alasan Retur"),
    _roles(
        "2 num, 10 num, 14 word, 15 money, 16 disc, 17 money",
        {3: "{invoice}\n{date}", 7: "{cust}\n{name}\n{addr}", 8: "{code}\n{person}", 9: "{pcode}\n{product}"}),
    data_col=9, date_col=3, total_cols=(10, 17), months="en",
    titles={(-9, 5): "{distributor}", (-7, 5): REPORT, (-5, 6): "{period}"})

# 33 kolom
LAYOUTS["L07"] = Layout(
    2, _header(
        "tanggal|nota|kode|nama|j_unit|sb|vol|j_bonus|h_unit|d_i|d_uang1|d_i2|d_uang2|j_harga|"
        "dinota1|dunota1|dinota2|dunota2|ppnu|jumlah|kd_sup|nm_sup|tipe|alamat|kecamatan|kota|"
        "kd_sls|nm_sls|plu|ope|barcode|noexp|droping"),
    _roles(
        "0 date, 1 invoice, 2 pcode, 3 product, 4 6 7 num, 5 word, 8 money, 9 11 14 16 num, 10 "
        "12 13 15 17-19 money, 20 cust, 21 name, 23 addr, 26 code, 27 person"),
    data_col=2, date_col=0, titles={(-2, 0): "{distributor}", (-1, 0): REPORT})

# 28 kolom, seperti L07 tanpa j_harga
LAYOUTS["L08"] = Layout(
    2, _header(
        "tanggal|nota|kode|nama|j_unit|sb|vol|j_bonus|h_unit|d_i|d_uang1|d_i2|d_uang2|dinota1|"
        "dunota1|dinota2|dunota2|ppnu|jumlah|kd_sup|nm_sup|tipe|alamat|kecamatan|kota|kd_sls|"
        "nm_sls|plu"),
    _roles(
        "0 date, 1 invoice, 2 pcode, 3 product, 4 6 7 num, 5 word, 8 money, 9 11 num, 10 12 "
        "money, 13 15 num, 14 16-18 money, 19 cust, 20 name, 22 addr, 25 code, 26 person"),
    data_col=2, date_col=0, titles={(-2, 0): "{distributor}", (-1, 0): "{period}"})

# 14 kolom, tanpa kode barang
LAYOUTS["L09"] = Layout(
    3, _header(
        "Customer Name|Customer No.|Invoice Date|Invoice No.|Invoice Type|QTY in PCS|Disc %|"
        "Amount|PPN|Item Description|Parent|Alamat|Item Ratio 2|Sales"),
    _roles(
        "0 name, 1 cust, 2 date, 3 invoice, 4 word, 5 12 num, 6 disc, 7 8 money, 9 product, 11 "
        "addr, 13 person"),
    data_col=9, date_col=2, titles={(-3, 0): "{distributor}", (-2, 0): "{period}", (-1, 0): REPORT})

# 13 kolom, angka berupa teks dengan koma desimal
LAYOUTS["L10"] = Layout(
    4, _header(
        "Type|Invoice No.|Invoice Date|Quantity|Unit|Amount|PPN|Item Description|Item No.|Cust "
        "Name|Cust No|Parent|Sales"),
    _roles(
        "0 4 word, 1 invoice, 2 date, 3 num, 5 6 money, 7 product, 8 pcode, 9 name, 10 cust, 12 "
        "person"),
    data_col=8, date_col=2, titles={(-4, 0): "{distributor}", (-3, 0): REPORT, (-2, 0): "{period}"})

# 10 kolom, banyak baris berisi spasi saja
LAYOUTS["L11"] = Layout(
    0, _header(
        "Salesman|Pelanggan|Alamat|Supplier|No Invoice|Tanggal Invoice|Produk|Quantity|Diskon|"
        "Total|"),
    _roles(
        "0 person, 2 addr, 3 principal, 4 invoice, 5 date, 6 product, 8 9 money",
        {1: "{cust} - {name}", 7: "{num} {word}"}),
    data_col=6, date_col=5, principal_col=3)

# 14 kolom, nama dan alamat dalam satu sel
LAYOUTS["L12"] = Layout(
    2, _header(
        "Sales|No Cust|Nama Cust|Description|Tanggal|Invoice No.|Tipe|QtyPcs|Disc %|Amount|PPn|"
        "Item No.|Item Desc|Parent"),
    _roles(
        "0 person, 1 cust, 4 date, 5 invoice, 6 word, 7 num, 8 disc, 9 10 money, 11 pcode, 12 "
        "product",
        {2: "{name} - {addr}"}),
    data_col=11, date_col=4, titles={(-2, 0): "{distributor} - {period}"})

# 67 kolom, Penjualan per Supplier
LAYOUTS["L13"] = Layout(
    0, _header(
        "Supplier|Alamat1|Alamat2|Kota|td_name|kategori|supplier_no|input_date|invoice_date|"
        "sku_id|Nart|sku_desc|sku_qty_invoiced_pcs|sku_qty_invoiced_cs|sku_qty_invoiced_cs|"
        "JmlTtl|@ Harga|sku_invoiced_amount|berat|JmlTtlPcs|DiscRp|sku_invoiced_net_sales_amount|"
        "D1|DiscPct|D2|DiscPct2|D3|DiscPct3|D4|DiscPct4|kode_channel|nama_channel|divisi|"
        "salesman_id|salesman_name|supervisor_id|supervisor_name|invoice_no|sales_order_no|"
        "total_amount|jenis_jual|store_type|customer_name|customer_number|address|Alamat2|Kota|"
        "KodeKatPelanggan|kelurahan|kecamatan|kotamadya|province|country|route|zone|section|area|"
        "regional|operation_type|call_cycle|phone_number|fax_number|customer_status|kode_pos|"
        "source_file|status_faktur|tanggal_kirim"),
    _roles(
        "0 principal, 7 8 66 date, 9 10 pcode, 11 product, 12-15 19 num, 16 17 20-22 24 26 28 39 "
        "money, 23 25 27 29 num, 34 person, 37 invoice, 40 65 word, 42 name, 43 cust, 44 addr"),
    data_col=9, date_col=8, principal_col=0)

# 48 kolom, Detail Penjualan, memuat principal lain
LAYOUTS["L14"] = Layout(
    8, _header(
        "Cabang|No Invoice / Retur|No Faktur Pajak|Tanggal|Divisi|Customer ID|Customer|Group|"
        "Type|Type NPWP|Address|ID Salesman|Name Salesman|Tanggal Jatuh Tempo|Payment Method|"
        "Payment Term|Product Code|Product|Principal|Group|Price|QTY Jual|QTY Bonus|Disc1|Disc1 "
        "Amount|Disc2|Disc2 Amount|Disc3|Disc3 Amount|Disc4|Disc4 Amount|Disc5|Disc5 Amount|"
        "Disc6|Disc6 Amount|Disc7|Disc7 Amount|Disc Global|Subtotal|PPN|Total|Tanggal Jatuh "
        "Tempo|Group Ekspedisi|Delivery Area|No SP|Tanggal Order|Notes|No Ref"),
    _roles(
        "1 invoice, 3 date, 5 cust, 6 name, 10 addr, 11 code, 16 pcode, 17 product, 18 principal,"
        " 20 money, 21 22 num, 23 25 27 29 31 33 35 37 num, 24 26 28 30 32 34 36 38-40 money",
        {12: "{code} - {person}"}),
    data_col=16, date_col=3, principal_col=18,
    titles={(-8, 0): REPORT, (-7, 0): "{period}", (-6, 0): "{distributor}"})

# 69 kolom; baris retur (kolom 0 kosong) memakai susunan kolom lain
LAYOUTS["L15"] = Layout(
    3, _header(
        "No|Scope Cabang|Provinsi|Kab/ Kota|Zona|Kode Customer|Nama Customer|List Customer|"
        "Alamat Customer|Kode Kecamatan|Nama Kecamatan|Contact Person|Telf Customer|No. HP "
        "Customer|TOP|Limit Piutang|Limit Nota|TMT Aktif|Tipe Customer|Kategori Customer|Kode "
        "Salesman||Bulan Faktur|Tgl Faktur|Tgl Jatuh Tempo|Token Faktur|No. Faktur|Kode Barang|"
        "Nama Barang|QTY Faktur|Satuan Faktur|QTY Terbesar|Satuan Terbesar|QTY Terkecil|Satuan "
        "Terkecil|Harga Faktur|Harga Sebelum Pot.|Disc. 1|Disc. 2|Disc. 3|Disc. 4|Disc. Value|"
        "Pot. Harga|Subtotal Faktur|DPP|PPN%|Nilai PPN|Nilai Faktur|Bonus?|Direktori|Supplier|"
        "Jenis Barang|Kategori Barang|Merk Barang|Sifat Barang|Volume Satuan|Satuan Terkecil|Tgl "
        "Order|No. Detail Sales Order|QTY Order|Satuan Order|Harga Order|Subtotal Order|"
        "Keterangan|Kode Customer Lama|Token Detail Penjualan|Nomor Seri e-Faktur|No. Muat "
        "Barang|Moving?"),
    _roles(
        "5 cust, 6 name, 8 addr, 20 code, 21 person, 23 date, 26 invoice, 27 pcode, 28 product, "
        "29 31 33 45 num, 30 32 34 word, 35 36 41-44 46 47 money, 37-40 disc"),
    data_col=27, date_col=23, titles={(-3, 0): "{distributor}", (-2, 0): "{period}"},
    alt=(0, _roles("5 cust, 6 name, 8 addr, 20 code, 21 person, 23 date, 26 invoice, 27 pcode, "
                   "28 product, 29 num, 30 word, 31-44 money")))

# 26 kolom, memuat nomor identitas yang harus hilang
LAYOUTS["L16"] = Layout(
    2, _header(
        "TGL FAKTUR|CABANG|NO FAKTUR|NOTA PELANGGAN|KODE SALES|NAMA SALES|KODE CUSTOMER|NAMA "
        "CUSTOMER|ALAMAT|KOTA|NAMA NPWP|NPWP|KTP|TIPE|KD GOLONGAN|KD BARANG|NAMA BARANG|JUMLAH|"
        "SATUAN|HARGA|DISKON #1|DISKON #2|DISKON #3|DISKON #4|SUBTOTAL|"),
    _roles(
        "0 date, 2 invoice, 4 code, 5 person, 6 cust, 7 name, 8 addr, 15 pcode, 16 product, 17 "
        "num, 18 word, 19 24 money, 20-23 disc"),
    data_col=15, date_col=0, titles={(-2, 0): "{distributor}", (-1, 0): "{period}"})

# Cetakan per halaman: header berulang, baris section dan subtotal
LAYOUTS["L17"] = Layout(
    6, _header(
        "||No. Faktur|||Tgl Faktur||No. Barang||||||Kuantitas||||||% Diskon||Jumlah||||||||Nama "
        "Penjual"),
    _roles(
        "2 invoice, 5 date, 7 pcode, 9 product, 11 21 money, 13 num, 19 disc, 23 cust, 25 name, "
        "27 addr, 29 person",
        {15: "{num} {word}", 17: "{num} {word}"}),
    data_col=7, date_col=5, section_col=1, total_cols=(13, 21),
    titles={(-6, 0): "{distributor}", (-5, 0): REPORT, (-4, 0): "{period}",
            (-2, 9): "Keterangan Barang", (-2, 23): "No. Pelanggan", (-2, 25): "Nama Pelanggan",
            (-1, 11): "Harga satuan Barang", (-1, 15): "Kts dalam Unit 2", (-1, 17): "Kts dalam Unit 3",
            (-1, 27): "Alamat 1 Pelanggan"})

# 13 kolom
LAYOUTS["L18"] = Layout(
    4, _header(
        "|ID Pelanggan |Nama Pelanggan|Alamat |Tanggal|Nomor #|Kode #|Nama Barang|Kuantitas|"
        "Satuan|Penjualan|Total Harga|SALESMAN"),
    _roles(
        "1 cust, 2 name, 3 addr, 4 date, 5 invoice, 6 pcode, 7 product, 8 num, 9 word, 10 11 "
        "money, 12 person"),
    data_col=6, date_col=4, total_cols=(10, 11), titles={(-4, 0): "{distributor}", (-3, 0): REPORT, (-2, 0): "{period}"})

# 38 kolom, Detail Jual Total; harga beli (27) dikosongkan
LAYOUTS["L19"] = Layout(
    2, _header(
        "NO|TGL1|NOJUAL|TANGGAL|KDCUST|NMCUST|ALAMAT|KDBRG|NMBRG|JUMLAH|SAT|HARGA|DISC|TOTAL|"
        "POTONGAN|PPN|CARABAYAR|SUBTOTAL|POTONGANRP|PPNRP|BAYAR|PIUTANG|KET|BARCODE|TERMIN|"
        "NMUSER|JMLJUAL|HBT|KECAMATAN|JAM|KDHRG|ISI|KDLOKASI|NMSUPL|KDSALES|NMSALES|NOMOR|TGLJTP"),
    _roles(
        "0 num, 2 invoice, 3 date, 4 cust, 5 name, 6 addr, 7 pcode, 8 product, 9 31 num, 10 word,"
        " 11-15 17-21 money, 34 code, 35 person"),
    data_col=7, date_col=3, titles={(-2, 0): REPORT})

# 20 kolom, Data Mentah
LAYOUTS["L20"] = Layout(
    0, _header(
        "Tanggal|No|KdCust|CustName|SalesName|ITEMID|NamaBrg|QTY|QtyInp|Satuan|Disc1|Disc2|Disc3|"
        "Disc4|Disc5|DiscRp|NominalDpp|Kategori|Kecamatan|Kota"),
    _roles(
        "0 date, 1 invoice, 2 cust, 3 name, 4 person, 5 pcode, 6 product, 7 8 10-14 num, 9 word, "
        "15 16 money"),
    data_col=5, date_col=0)

# Teks berpemisah tab tanpa header
LAYOUTS["L21"] = Layout(
    None, (None,) * 19,
    _roles(
        "0 date, 1 cust, 2 name, 3 addr, 6 invoice, 7 pcode, 8 product, 10 word, 11 num, 12 13 "
        "15-17 money, 18 person"),
    data_col=7, date_col=0, out="tab")

# 7 kolom berselang kosong, tanpa kode customer
LAYOUTS["L22"] = Layout(
    4, _header(
        "|No. Faktur||Tgl Faktur||Nama Penjual||Nama Pelanggan||Keterangan Barang||Kuantitas||"
        "Jumlah"),
    _roles(
        "1 invoice, 3 date, 5 person, 9 product, 11 num, 13 money",
        {7: "{name} /{addr}/"}),
    data_col=9, date_col=3, total_cols=(11, 13),
    titles={(-4, 0): "{distributor}", (-3, 0): REPORT, (-2, 0): "{period}"})

