import streamlit as st
import pandas as pd
import sqlite3
from datetime import datetime, timedelta
import plotly.express as px
import math

# =====================================================================
# 📌 SİSTEM PARAMETRELERİ (IE VE ME ORTAK VERİ HAVUZU)
# Kaynak: Project Report 1, Bölüm 4.1 (IE-1, IE-2, ME-1 ve ME-3 değerleri raporla aynıdır)
# =====================================================================
# IE-1 Parametreleri (Kapasite ve Talep Modeli)
GUNLUK_YEMEK_PORSIYONU = 140        # IE-1: Pilot istasyon senaryosu (porsiyon/gün)
PORSIYON_BASINA_ATIK_KG = 0.12      # IE-1: Tasarım varsayımı, sahada tartımla doğrulanacak (kg/porsiyon)
TALAS_ORANI = 0.20                  # IE-1: Islak atık başına kuru talaş (kg/kg), r_c
YIGIN_YOGUNLUGU_KG_L = 0.55         # IE-1: Karışım yığın yoğunluğu (kg/L)
DOLULUK_ORANI = 0.65                # IE-1: Tambur doluluk oranı f (%35 hava boşluğu)
DONGU_SURESI_GUN = 21               # IE-1: Kapasite modelindeki kalış süresi (gün)
KALIS_SURESI_GUN = 20               # IE-2: Önerilen çizelge (Alternatif B) - tamburda kalış süresi (gün)
DOLUM_SURESI_GUN = 5                # IE-1/IE-2: Bir tamburun atık kabul ettiği gün sayısı

# IE-2 Parametreleri (Çizelgeleme) - işletme denemesiyle kalibre edilecek
KOMPOST_VERIM_ORANI = 0.38          # IE-2: Toplam karışıma göre hasat oranı (IE-1'in 2,8 t/yıl değerine karşılık gelir; pilotta kalibre edilecek)
DONDURME_SURESI_DK = 5.0            # IE-2: Tambur başına günlük döndürme süresi (yer tutucu)
GUNLUK_DOLUM_SURESI_DK = 15.0       # IE-2: Günlük atık ayırma + talaş karıştırma + yükleme (yer tutucu)
BOSALTMA_SURESI_DK = 60.0           # IE-2: Parti başına boşaltma ve olgunlaştırma alanına taşıma (yer tutucu)

# IE-3 Parametreleri - IE-3 ekibinden kesin veri bekleniyor (yer tutucu)
GUBRE_KG_FIYATI_TL = 5.0            # IE-3: Kompost kg bazlı tasarruf değeri
TAMBUR_BIRIM_MALIYETI_TL = 15000.0  # IE-3: Tambur başına CAPEX

# ME Parametreleri
TAMBUR_HACMI_L = 300.0              # IE-1/ME-1: Tambur iç hacmi (L)
TAMBUR_YARICAPI_M = 0.30            # Ortak değer: iç yarıçap r1 (Ø600 mm, ME-1/ME-3)
TAMBUR_UZUNLUK_M = 1.06             # Ortak değer: tambur iç boyu L (ME-1/ME-3)
BOS_TAMBUR_KUTLESI_KG = 72.9        # ME-1: Boş tambur kütlesi (gövde, kapaklar, yalıtım)
EN_KOTU_YOGUNLUK_KG_M3 = 800.0      # ME-1: Dayanım ve tork hesabındaki en kötü durum yoğunluğu
INSAN_KOL_KUVVETI_N = 150.0         # ME-2: Operatör manuel çevirme kuvveti (N)
KOL_UZUNLUGU_M = 0.3                # ME-2: Krank kolu uzunluğu (varsayım, m)
ME2_ISLAK_YUK_KG = 107.0            # ME-2: Tork hesabındaki ıslak yük (kg)
ME2_MOMENT_KOLU_M = 0.20            # ME-2: Ağırlık merkezinin moment kolu (varsayım, m)
ME2_DISLI_VERIMI = 0.85             # ME-2: Dişli kutusu verimi (varsayım)
ME2_SECILEN_ORAN = 10               # ME-2: Seçilen dişli oranı
HEDEF_IC_SICAKLIK_C = 60.0          # ME-3: Termofilik evre iç sıcaklık (°C)
DIS_ORTAM_SICAKLIK_C = 0.0          # ME-3: Kış şartları dış ortam (°C)
CELIK_KALINLIGI_M = 0.002           # ME-3: AISI 304 gövde kalınlığı (m)
CELIK_K_KATSAYISI = 15.0            # ME-3: Paslanmaz çelik ısı iletim katsayısı (W/m.K)
YALITIM_K_KATSAYISI = 0.026         # ME-3: Poliüretan köpük ısı iletim katsayısı (W/m.K)
H_IC = 25.0                         # ME-3: İç taşınım katsayısı (W/m².K)
H_DIS = 10.0                        # ME-3: Dış doğal taşınım katsayısı (W/m².K)
SECILEN_YALITIM_MM = 50             # ME-3: Seçilen poliüretan kalınlığı (mm)

# Türetilmiş değerler (IE-1 Denklem 2-8)
FAYDALI_HACIM_L = TAMBUR_HACMI_L * DOLULUK_ORANI                      # V_eff
MAKS_KARISIM_KG = FAYDALI_HACIM_L * YIGIN_YOGUNLUGU_KG_L              # M_max
GUNLUK_ATIK_KG = GUNLUK_YEMEK_PORSIYONU * PORSIYON_BASINA_ATIK_KG     # W_day
GUNLUK_KARISIM_KG = GUNLUK_ATIK_KG * (1 + TALAS_ORANI)                # M_day
GUNLUK_KARISIM_L = GUNLUK_KARISIM_KG / YIGIN_YOGUNLUGU_KG_L           # V_day
TAMBUR_SAYISI = math.ceil(GUNLUK_KARISIM_L * DONGU_SURESI_GUN / FAYDALI_HACIM_L)  # K
# =====================================================================

# --- VERİTABANI BAĞLANTISI (SQLite) ---
conn = sqlite3.connect('kompost_sistemi.db', check_same_thread=False)
c = conn.cursor()
c.execute('''
    CREATE TABLE IF NOT EXISTS uretim_partileri (
        parti_no INTEGER PRIMARY KEY AUTOINCREMENT,
        baslangic_tarihi DATE,
        bitis_tarihi DATE,
        atik_miktari_kg REAL,
        karbon_miktari_kg REAL,
        durum TEXT,
        tambur_no INTEGER
    )
''')
# Eski veritabanlarında tambur sütunu yoksa ekle
if 'tambur_no' not in [s[1] for s in c.execute("PRAGMA table_info(uretim_partileri)")]:
    c.execute("ALTER TABLE uretim_partileri ADD COLUMN tambur_no INTEGER DEFAULT 1")
conn.commit()

def parti_sil(p_no):
    c.execute("DELETE FROM uretim_partileri WHERE parti_no=?", (p_no,))
    conn.commit()

def tambur_dolu_mu(tambur, baslangic, bitis):
    # Aynı tamburda tarih aralığı çakışan parti var mı?
    c.execute("SELECT COUNT(*) FROM uretim_partileri WHERE tambur_no=? AND baslangic_tarihi < ? AND bitis_tarihi > ?",
              (tambur, bitis.isoformat(), baslangic.isoformat()))
    return c.fetchone()[0] > 0

def dongu_plani(k, dolum_gun, dongu_gun, ufuk_gun):
    # Dolum pencerelerini, en erken boşalan tambura sırayla atar; atık kabul edilemeyen günleri sayar
    serbest = [0] * k
    plan, t, bosluk = [], 0, 0
    while t < ufuk_gun:
        i = min(range(k), key=lambda j: serbest[j])
        bas = max(t, serbest[i])
        bosluk += bas - t
        plan.append({"tambur": i + 1, "bas": bas, "dolum_bit": bas + dolum_gun, "bitis": bas + dongu_gun})
        serbest[i] = bas + dongu_gun
        t = bas + dolum_gun
    return plan, bosluk

def isi_kaybi_w(yalitim_mm):
    # ME-3 silindirik ısıl direnç ağı: iç taşınım + çelik + yalıtım + dış taşınım
    r1 = TAMBUR_YARICAPI_M
    r2 = r1 + CELIK_KALINLIGI_M
    r3 = r2 + yalitim_mm / 1000
    L = TAMBUR_UZUNLUK_M
    r_ic = 1 / (2 * math.pi * r1 * L * H_IC)
    r_celik = math.log(r2 / r1) / (2 * math.pi * CELIK_K_KATSAYISI * L)
    r_yalitim = math.log(r3 / r2) / (2 * math.pi * YALITIM_K_KATSAYISI * L)
    r_dis = 1 / (2 * math.pi * r3 * L * H_DIS)
    return (HEDEF_IC_SICAKLIK_C - DIS_ORTAM_SICAKLIK_C) / (r_ic + r_celik + r_yalitim + r_dis)

# --- ARAYÜZ ANA AYARLARI ---
st.set_page_config(page_title="MÜH401 Karar Destek Sistemi", layout="wide", page_icon="⚙️")
st.title("♻️ Mekanik Kompost Tamburu - Karar Destek Sistemi (DSS)")

# Kural 1: Geçici Veri Uyarısı
st.warning("**DİKKAT:** IE-1, IE-2, ME-1, ME-2 ve ME-3 parametreleri Project Report 1 ile uyumludur. IE-3 sekmesindeki değerler ile işçilik süreleri, ilgili iş paketlerinden kesin veri gelene kadar yer tutucu (dummy) değerlerdir. Kayıtlı partiler test verisidir.")

# --- SOL MENÜ: YENİ VERİ GİRİŞİ ---
st.sidebar.header("📥 Operasyonel Veri Girişi (Batch)")
with st.sidebar.form("veri_giris_formu"):
    tambur = st.selectbox("Tambur", list(range(1, TAMBUR_SAYISI + 1)), format_func=lambda x: f"Tambur {x}")
    tarih = st.date_input("Dolum Başlangıç Tarihi", datetime.today())
    atik_kg = st.number_input("Toplam Yemek Atığı (kg)", min_value=0.0, format="%.1f",
                              help=f"{DOLUM_SURESI_GUN} günlük dolum süresince tambura girecek toplam atık")
    onerilen_talas = atik_kg * TALAS_ORANI

    if atik_kg > 0:
        st.info(f"💡 IE-1 karışım oranına (r_c = {TALAS_ORANI}) göre önerilen talaş: **{onerilen_talas:.1f} kg**")

    talas_kg = st.number_input("Eklenen Talaş (kg)", min_value=0.0, value=float(onerilen_talas) if atik_kg > 0 else 0.0, format="%.1f")
    kaydet_btn = st.form_submit_button("Üretim Döngüsünü Başlat")

    if kaydet_btn and atik_kg > 0:
        bitis = tarih + timedelta(days=KALIS_SURESI_GUN)
        if atik_kg + talas_kg > MAKS_KARISIM_KG:
            st.error(f"Kapasite aşıldı: karışım {atik_kg + talas_kg:.1f} kg > M_max = {MAKS_KARISIM_KG:.2f} kg (%{DOLULUK_ORANI*100:.0f} doluluk).")
        elif tambur_dolu_mu(tambur, tarih, bitis):
            st.error(f"Tambur {tambur} bu tarih aralığında başka bir partiyle meşgul.")
        else:
            c.execute("INSERT INTO uretim_partileri (baslangic_tarihi, bitis_tarihi, atik_miktari_kg, karbon_miktari_kg, durum, tambur_no) VALUES (?, ?, ?, ?, ?, ?)",
                      (tarih.isoformat(), bitis.isoformat(), atik_kg, talas_kg, 'Aktif', tambur))
            conn.commit()
            st.success("Yeni üretim partisi sisteme kaydedildi.")
            st.rerun()

# --- VERİTABANINDAN AKTİF VERİLERİN ÇEKİLMESİ ---
df = pd.read_sql_query("SELECT * FROM uretim_partileri ORDER BY tambur_no, baslangic_tarihi", conn)
if not df.empty:
    df['baslangic_tarihi'] = pd.to_datetime(df['baslangic_tarihi'])
    df['bitis_tarihi'] = pd.to_datetime(df['bitis_tarihi'])
    bugun = pd.to_datetime(datetime.today().date())
    df['gecen_gun'] = (bugun - df['baslangic_tarihi']).dt.days
    df['gecen_gun'] = df['gecen_gun'].apply(lambda x: min(max(x, 0), KALIS_SURESI_GUN))
    df = df.reset_index(drop=True)
    df['Gosterim_No'] = df.index + 1

    st.sidebar.markdown("---")
    csv = df.to_csv(index=False).encode('utf-8-sig')
    st.sidebar.download_button(label="📥 DSS Raporunu Dışa Aktar (.csv)", data=csv, file_name='MÜH401_Sistem_Raporu.csv', mime='text/csv')

# =====================================================================
# Kural 3: SEKME (TAB) HİYERARŞİSİ
# =====================================================================
tabs = st.tabs([
    "🏠 WBS & Ekip",
    "⚖️ IE-1: Kapasite",
    "📋 IE-2: Çizelgeleme",
    "💰 IE-3: Finans",
    "📐 ME-1: Mekanik Tasarım",
    "⚙️ ME-2: Kinematik",
    "🔥 ME-3: Termodinamik"
])

tab_wbs, tab_ie1, tab_ie2, tab_ie3, tab_me1, tab_me2, tab_me3 = tabs

# -----------------------------------------------------------
# SEKME 1: WBS & EKİP
# -----------------------------------------------------------
with tab_wbs:
    st.header("Kurumsal Ekip Dağılımı ve İş Kırılım Yapısı (WBS)")
    st.markdown("Kampüs atık yönetimi projesi kapsamında görev alan disiplinler arası (Endüstri ve Makine) mühendislik ekibinin güncel organizasyon şeması aşağıda belirtilmiştir.")

    # Kural 2: Kesin Ekip Dağılımı
    st.markdown("""
    *   **Proje Lideri:** Yusuf Bora Çavdar
    *   **Endüstri Ekibi:**
        *   **IE-1 (Kapasite & Talep):** Semih Bora Çiftçi & Efe Çamlık
        *   **IE-2 (Çizelgeleme & Proje Yönetimi):** Yusuf Bora Çavdar
        *   **IE-3 (Finans & ROI):** Azra Sıla Cömert
    *   **Makine Ekibi:**
        *   **ME-1 (Kapasite, Kütle & Statik):** Çağatay Çetinkaya & Akif Emir Bilici
        *   **ME-2 (Kinematik & Redüktör):** Mehmet Kayhan & Hüseyin Onur Çolaker
        *   **ME-3 (Termodinamik & Isı Transferi):** Sezginhan Binay & Ramazan Çalgıcı
    """)

# -----------------------------------------------------------
# SEKME 2: IE-1 KAPASİTE
# -----------------------------------------------------------
with tab_ie1:
    st.header("IE-1: Tesis Kapasite ve Talep Modellemesi")
    st.markdown("Günlük porsiyon sayısından günlük karışım hacmine, oradan 21 günlük kalış süresi boyunca gereken tambur adedine geçiş (Project Report 1, Denklem 2-8).")

    st.latex(r"W_{day} = N \cdot w \qquad M_{day} = W_{day}(1 + r_c) \qquad V_{day} = M_{day} / d")
    st.latex(r"V_{eff} = V_{drum} \cdot f \qquad K = \left\lceil \frac{V_{day} \cdot T_{cycle}}{V_{eff}} \right\rceil")

    c1, c2, c3 = st.columns(3)
    c1.metric("Günlük Porsiyon (N)", f"{GUNLUK_YEMEK_PORSIYONU}")
    c1.metric("Günlük Ham Atık (W_day)", f"{GUNLUK_ATIK_KG:.2f} kg")
    c2.metric("Günlük Karışım (M_day)", f"{GUNLUK_KARISIM_KG:.2f} kg")
    c2.metric("Günlük Karışım Hacmi (V_day)", f"{GUNLUK_KARISIM_L:.2f} L")
    c3.metric("21 Günlük Hacim İhtiyacı", f"{GUNLUK_KARISIM_L * DONGU_SURESI_GUN:.2f} L")
    c3.metric("Gerekli Tambur Adedi (K)", f"{TAMBUR_SAYISI} × {TAMBUR_HACMI_L:.0f} L")

# -----------------------------------------------------------
# SEKME 3: IE-2 ÇİZELGELEME
# -----------------------------------------------------------
with tab_ie2:
    st.header("IE-2: Kesikli Üretim (Batch) Çizelgelemesi ve Kütle Dengesi")
    st.markdown("Tambur bazlı dolum/kapalı süreç takibi, sıralı dolum planının sürekliliği, kütle dengesi ve operatör iş emirleri.")

    st.latex(r"M_{harvest} = (M_{waste} + M_{sawdust}) \times \eta_{yield}")

    # --- Döngüsel plan analizi ---
    st.subheader("Sıralı Dolum Planı ve Süreklilik Kontrolü")
    st.latex(r"\text{Süreklilik: } K \cdot F \ge T_{cycle} \qquad \text{Kapasite: } F \cdot V_{day} \le V_{eff}")
    p1, p2, p3 = st.columns(3)
    k_plan = p1.number_input("Tambur adedi (K)", min_value=1, value=TAMBUR_SAYISI, step=1)
    f_plan = p2.number_input("Dolum penceresi (F, gün)", min_value=1, value=DOLUM_SURESI_GUN, step=1)
    t_plan = p3.number_input("Tamburda kalış (T_cycle, gün)", min_value=1, value=KALIS_SURESI_GUN, step=1)
    plan, bosluk = dongu_plani(k_plan, f_plan, t_plan, 84)
    dolum_hacmi = f_plan * GUNLUK_KARISIM_L

    m1, m2, m3 = st.columns(3)
    m1.metric("Dolum Başına Hacim (F·V_day)", f"{dolum_hacmi:.1f} L", f"{FAYDALI_HACIM_L - dolum_hacmi:.1f} L boşluk", delta_color="normal" if dolum_hacmi <= FAYDALI_HACIM_L else "inverse")
    m2.metric("K·F / T_cycle", f"{k_plan * f_plan} / {t_plan} gün")
    m3.metric("Atık Kabul Edilemeyen Gün (84 gün)", f"{bosluk} gün")
    if dolum_hacmi > FAYDALI_HACIM_L:
        st.error("Dolum penceresi tamburun faydalı hacmini aşıyor.")
    if bosluk > 0:
        st.warning(f"Tüm tamburlar kapalı süreçteyken {bosluk} gün boyunca atık kabul edilemiyor; K veya F artırılmalı ya da ara depolama planlanmalı.")

    plan_bas = pd.to_datetime(datetime.today().date())
    plan_satir = []
    for p in plan:
        plan_satir.append({"Tambur": f"Tambur {p['tambur']}", "Faz": "Dolum", "Başlangıç": plan_bas + timedelta(days=p['bas']), "Bitiş": plan_bas + timedelta(days=p['dolum_bit'])})
        plan_satir.append({"Tambur": f"Tambur {p['tambur']}", "Faz": "Kapalı süreç", "Başlangıç": plan_bas + timedelta(days=p['dolum_bit']), "Bitiş": plan_bas + timedelta(days=p['bitis'])})
    fig_plan = px.timeline(pd.DataFrame(plan_satir), x_start="Başlangıç", x_end="Bitiş", y="Tambur", color="Faz", height=280)
    fig_plan.update_yaxes(autorange="reversed")
    st.plotly_chart(fig_plan, width="stretch")

    gunluk_isgucu_dk = k_plan * DONDURME_SURESI_DK + GUNLUK_DOLUM_SURESI_DK + BOSALTMA_SURESI_DK / f_plan
    st.metric("Tahmini Günlük İşgücü (yer tutucu süreler)", f"{gunluk_isgucu_dk:.0f} dk/gün ≈ {gunluk_isgucu_dk / 60:.2f} adam-saat")

    # --- Gerçekleşen partiler ---
    st.subheader("Kayıtlı Partiler")
    if not df.empty:
        gantt = []
        for _, row in df.iterrows():
            dolum_bitis = row['baslangic_tarihi'] + timedelta(days=DOLUM_SURESI_GUN)
            gantt.append({"Tambur": f"Tambur {row['tambur_no']}", "Faz": "Dolum", "Başlangıç": row['baslangic_tarihi'], "Bitiş": dolum_bitis})
            gantt.append({"Tambur": f"Tambur {row['tambur_no']}", "Faz": "Kapalı süreç", "Başlangıç": dolum_bitis, "Bitiş": row['bitis_tarihi']})
        fig = px.timeline(pd.DataFrame(gantt), x_start="Başlangıç", x_end="Bitiş", y="Tambur", color="Faz", height=300)
        fig.update_yaxes(autorange="reversed")
        st.plotly_chart(fig, width="stretch")

        st.subheader("Saha Operasyonları ve İşçi Yönergeleri")
        cols = st.columns(3)
        for index, row in df.iterrows():
            with cols[index % 3]:
                with st.container(border=True):
                    # Detaylı Tarih ve Kütle Verileri
                    baslangic_str = row['baslangic_tarihi'].strftime('%d.%m.%Y')
                    bitis_str = row['bitis_tarihi'].strftime('%d.%m.%Y')

                    st.markdown(f"### Tambur {row['tambur_no']} · Parti #{row['Gosterim_No']} | Gün: {row['gecen_gun']}/{KALIS_SURESI_GUN}")
                    st.progress(row['gecen_gun'] / KALIS_SURESI_GUN)

                    st.markdown(f"**📅 Süreç:** {baslangic_str} ➡️ {bitis_str}")
                    st.markdown(f"**🍏 Yemek Atığı:** {row['atik_miktari_kg']} kg")
                    st.markdown(f"**🪵 Talaş:** {row['karbon_miktari_kg']} kg")

                    toplam_girdi = row['atik_miktari_kg'] + row['karbon_miktari_kg']
                    beklenen_cikti = toplam_girdi * KOMPOST_VERIM_ORANI
                    st.markdown(f"🌱 **Beklenen Hasat (Kütle Dengesi):** {beklenen_cikti:.1f} kg")
                    st.markdown(f"📦 **Doluluk:** {toplam_girdi / MAKS_KARISIM_KG * 100:.0f}% (M_max = {MAKS_KARISIM_KG:.2f} kg)")

                    st.markdown("---")
                    st.markdown("👷 **İşçi Operasyon Yönergesi:**")

                    if row['gecen_gun'] >= KALIS_SURESI_GUN:
                        st.error(f"🛑 SÜREÇ TAMAMLANDI. Tamburu bugün ({bitis_str}) boşaltın. Çıkan materyali olgunlaştırma alanına sevk edin.")
                    elif row['gecen_gun'] < DOLUM_SURESI_GUN:
                        st.info(f"📥 Dolum fazı ({row['gecen_gun'] + 1}/{DOLUM_SURESI_GUN}. gün). Günlük atığı ayıklayıp talaşla karıştırarak yükleyin, ardından tamburu döndürün.")
                    else:
                        st.warning("⏳ Kapalı süreç. Yeni atık eklemeyin; oksijen sirkülasyonu için tamburu günde bir kez döndürün.")

                    if st.button("🗑️ Kaydı Sil", key=f"sil_{row['parti_no']}"):
                        parti_sil(row['parti_no'])
                        st.rerun()
    else:
        st.warning("Aktif üretim partisi (batch) bulunmuyor. Operasyonel veri girişi beklenmektedir.")

# -----------------------------------------------------------
# SEKME 4: IE-3 FİNANS
# -----------------------------------------------------------
with tab_ie3:
    st.header("IE-3: Mühendislik Ekonomisi ve Yatırım Getirisi (ROI)")
    st.markdown("Sabit sermaye yatırımı (CAPEX) ile süreç çıktılarından elde edilecek finansal faydanın başa baş noktası analizi. **Birim maliyet ve gübre fiyatı IE-3 ekibinden beklenen yer tutucu değerlerdir.**")

    toplam_capex = TAMBUR_SAYISI * TAMBUR_BIRIM_MALIYETI_TL
    yillik_kompost_kg = GUNLUK_KARISIM_KG * 365 * KOMPOST_VERIM_ORANI
    yillik_tasarruf = yillik_kompost_kg * GUBRE_KG_FIYATI_TL
    st.latex(r"CAPEX = K \times C_{unit}")
    st.latex(r"S_{annual} = M_{harvest,annual} \times P_{fertilizer}")

    c1, c2, c3 = st.columns(3)
    c1.metric(f"Toplam CAPEX ({TAMBUR_SAYISI} Tambur)", f"{toplam_capex:,.2f} ₺")
    c2.metric("Yıllık Kompost / Tasarruf", f"{yillik_kompost_kg:,.0f} kg", f"+ {yillik_tasarruf:,.2f} ₺")
    c3.metric("Basit Geri Ödeme (OPEX hariç)", f"{toplam_capex / yillik_tasarruf:.1f} yıl")

    if not df.empty:
        toplam_beklenen_gubre = (df['atik_miktari_kg'] + df['karbon_miktari_kg']).sum() * KOMPOST_VERIM_ORANI
        st.metric("Kayıtlı Partilerden Beklenen Tasarruf", f"+ {toplam_beklenen_gubre * GUBRE_KG_FIYATI_TL:,.2f} ₺")

# -----------------------------------------------------------
# SEKME 5: ME-1 MEKANİK TASARIM
# -----------------------------------------------------------
with tab_me1:
    st.header("ME-1: Kütle, Statik Dayanım ve Şaft Tasarımı")
    st.markdown("Tambur hacmi, dönen kütle ve şaft eğilme gerilmesi. **Malzeme ve mil sonuçları ME-1 raporundan alınmıştır; ortak tambur ölçüsü Ø600 × 1060 mm'dir.**")

    tambur_hacmi = math.pi * (TAMBUR_YARICAPI_M ** 2) * TAMBUR_UZUNLUK_M
    donen_kutle = MAKS_KARISIM_KG + BOS_TAMBUR_KUTLESI_KG

    st.latex(r"V_{tambur} = \pi \cdot r^2 \cdot L")
    st.latex(r"\sigma_{egilme} = \frac{M \cdot c}{I} \le \frac{S_y}{n}")

    col_m1_1, col_m1_2 = st.columns(2)
    col_m1_1.metric("Tambur Yarıçapı (r) & Uzunluk (L)", f"{TAMBUR_YARICAPI_M}m x {TAMBUR_UZUNLUK_M}m")
    col_m1_1.metric("Teorik İç Hacim (V)", f"{tambur_hacmi * 1000:.0f} L")

    col_m1_2.metric("Maks. Islak Karışım (M_max)", f"{MAKS_KARISIM_KG:.2f} kg")
    col_m1_2.metric("Toplam Dönen Kütle", f"{donen_kutle:.2f} kg")
    col_m1_2.metric("Malzeme / Akma Dayanımı", "AISI 304 ≈ 215 MPa, Ø55 mm mil (ME-1)")

# -----------------------------------------------------------
# SEKME 6: ME-2 KİNEMATİK
# -----------------------------------------------------------
with tab_me2:
    st.header("ME-2: Kinematik Analiz ve Redüktör (Dişli) Tasarımı")
    st.markdown("Elle döndürme için tork ihtiyacı ve dişli oranı (Project Report 1, Bölüm 4.1.3). Moment kolu, kol kuvveti, kol uzunluğu ve verim ön tasarım varsayımlarıdır; yatak sürtünmesi henüz dahil değildir.")

    gerekli_tork = ME2_ISLAK_YUK_KG * 9.81 * ME2_MOMENT_KOLU_M
    insan_torku = INSAN_KOL_KUVVETI_N * KOL_UZUNLUGU_M
    minimum_oran = gerekli_tork / (insan_torku * ME2_DISLI_VERIMI)
    cikis_torku = insan_torku * ME2_SECILEN_ORAN * ME2_DISLI_VERIMI
    gerekli_kuvvet = gerekli_tork / (KOL_UZUNLUGU_M * ME2_SECILEN_ORAN * ME2_DISLI_VERIMI)

    st.latex(r"T = m \cdot g \cdot d")
    st.latex(r"T_{input} = F \cdot L")
    st.latex(r"i_{min} = \frac{T}{T_{input} \cdot \eta}")

    col_m2_1, col_m2_2 = st.columns(2)
    col_m2_1.metric("Gerekli Tork", f"{gerekli_tork:.2f} Nm")
    col_m2_1.metric("Operatör Torku", f"{insan_torku:.1f} Nm")
    col_m2_1.metric("Minimum Dişli Oranı", f"{minimum_oran:.2f} : 1")

    col_m2_2.metric("Seçilen Dişli Oranı", f"{ME2_SECILEN_ORAN} : 1")
    col_m2_2.metric("Çıkış Torku", f"{cikis_torku:.1f} Nm", f"Güvenlik oranı {cikis_torku / gerekli_tork:.2f}")
    col_m2_2.metric("Gerekli El Kuvveti", f"{gerekli_kuvvet:.2f} N")

# -----------------------------------------------------------
# SEKME 7: ME-3 TERMODİNAMİK
# -----------------------------------------------------------
with tab_me3:
    st.header("ME-3: Termodinamik ve Isı Transferi Analizi")
    st.markdown("Termofilik evrenin korunması için silindirik çok katmanlı ısıl direnç ağı (iç taşınım + AISI 304 çelik + poliüretan + dış doğal taşınım).")

    st.latex(r"R_{total} = \frac{1}{2\pi r_1 L h_{in}} + \frac{\ln(r_2/r_1)}{2\pi k_{steel} L} + \frac{\ln(r_3/r_2)}{2\pi k_{ins} L} + \frac{1}{2\pi r_3 L h_{out}}")
    st.latex(r"\dot{Q}_{loss} = \frac{T_{inner} - T_{ambient}}{R_{total}}")

    yalitim_mm = st.slider("Poliüretan yalıtım kalınlığı (mm)", 0, 100, SECILEN_YALITIM_MM, step=5)
    q_yalitimsiz = isi_kaybi_w(0)
    q_secili = isi_kaybi_w(yalitim_mm)

    col_m3_1, col_m3_2 = st.columns(2)
    col_m3_1.metric("Dış Ortam / İç Hedef", f"{DIS_ORTAM_SICAKLIK_C} °C / {HEDEF_IC_SICAKLIK_C} °C")
    col_m3_1.metric("Isı İletim Katsayısı (k)", f"{YALITIM_K_KATSAYISI} W/m·K")
    col_m3_2.metric("Yalıtımsız Isı Kaybı", f"{q_yalitimsiz:.1f} W")
    col_m3_2.metric(f"{yalitim_mm} mm Yalıtımla Isı Kaybı", f"{q_secili:.1f} W", f"-%{(1 - q_secili / q_yalitimsiz) * 100:.1f}", delta_color="inverse")

    kalinliklar = list(range(0, 105, 5))
    fig_isi = px.line(pd.DataFrame({"Yalıtım (mm)": kalinliklar, "Isı kaybı (W)": [isi_kaybi_w(t) for t in kalinliklar]}),
                      x="Yalıtım (mm)", y="Isı kaybı (W)", markers=True, height=300)
    st.plotly_chart(fig_isi, width="stretch")
    st.caption("Not: Tambur kapak (uç) yüzeylerinden olan kayıp bu modelde ihmal edilmiştir (ME-3 raporu ile aynı varsayım).")
