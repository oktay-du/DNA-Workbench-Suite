const keys = [
  "Half-brother", "Half-sister", "Position", "No possible transmission at this position.",
  "Documented family paths, not genetically confirmed relationships.",
] as const;

const rows: Readonly<Record<string, readonly string[]>> = {
  de: ["Halbbruder", "Halbschwester", "Position", "An dieser Position ist keine Übertragung möglich.", "Dokumentierte Familienwege ohne genetische Bestätigung."],
  tr: ["Anne veya baba bir erkek kardeş", "Anne veya baba bir kız kardeş", "Konum", "Bu konumda olası bir aktarım yok.", "Belgelenmiş aile bağları genetik olarak doğrulanmamıştır."],
  es: ["Medio hermano", "Media hermana", "Posición", "No hay una transmisión posible en esta posición.", "Vínculos familiares documentados sin confirmación genética."],
  fr: ["Demi-frère", "Demi-sœur", "Position", "Aucune transmission possible à cette position.", "Liens familiaux documentés sans confirmation génétique."],
  pt: ["Meio-irmão", "Meia-irmã", "Posição", "Não há transmissão possível nesta posição.", "Laços familiares documentados sem confirmação genética."],
  it: ["Fratello con un genitore in comune", "Sorella con un genitore in comune", "Posizione", "Nessuna trasmissione possibile in questa posizione.", "Legami familiari documentati senza conferma genetica."],
  nl: ["Halfbroer", "Halfzus", "Positie", "Op deze positie is geen overdracht mogelijk.", "Vastgelegde familiebanden zonder genetische bevestiging."],
  sv: ["Halvbror", "Halvsyster", "Position", "Ingen möjlig överföring vid denna position.", "Dokumenterade familjeband utan genetisk bekräftelse."],
  el: ["Ετεροθαλής αδελφός", "Ετεροθαλής αδελφή", "Θέση", "Δεν είναι δυνατή η μεταβίβαση σε αυτή τη θέση.", "Καταγεγραμμένοι οικογενειακοί δεσμοί χωρίς γενετική επιβεβαίωση."],
  cs: ["Polorodý bratr", "Polorodá sestra", "Pozice", "Na této pozici není přenos možný.", "Zdokumentované rodinné vazby bez genetického potvrzení."],
  ro: ["Frate pe jumătate", "Soră pe jumătate", "Poziție", "Nu există nicio transmitere posibilă la această poziție.", "Legături de familie documentate, fără confirmare genetică."],
  hu: ["Féltestvér (fiú)", "Féltestvér (lány)", "Pozíció", "Ezen a pozíción nincs lehetséges öröklődés.", "Dokumentált családi kapcsolatok genetikai megerősítés nélkül."],
  pl: ["Brat przyrodni", "Siostra przyrodnia", "Pozycja", "Brak możliwego przekazania alleli w tej pozycji.", "Udokumentowane więzi rodzinne bez potwierdzenia genetycznego."],
  uk: ["Неповнорідний брат", "Неповнорідна сестра", "Позиція", "У цій позиції передавання неможливе.", "Задокументовані родинні зв’язки без генетичного підтвердження."],
  ru: ["Неполнородный брат", "Неполнородная сестра", "Позиция", "В этой позиции передача невозможна.", "Документированные родственные связи без генетического подтверждения."],
  ar: ["أخ من أحد الوالدين", "أخت من أحد الوالدين", "الموضع", "لا يوجد انتقال وراثي ممكن في هذا الموضع.", "روابط عائلية موثقة دون تأكيد وراثي."],
  fa: ["برادر ناتنی با یک والد مشترک", "خواهر ناتنی با یک والد مشترک", "موقعیت", "در این موقعیت انتقال ژنتیکی ممکنی وجود ندارد.", "پیوندهای خانوادگی ثبت‌شده و بدون تأیید ژنتیکی."],
  ur: ["ایک مشترک والد یا والدہ سے بھائی", "ایک مشترک والد یا والدہ سے بہن", "مقام", "اس مقام پر وراثتی منتقلی ممکن نہیں۔", "درج شدہ خاندانی روابط کی جینیاتی تصدیق نہیں ہوئی۔"],
  hi: ["एक साझा माता या पिता वाला भाई", "एक साझा माता या पिता वाली बहन", "स्थिति", "इस स्थिति पर आनुवंशिक संचरण संभव नहीं है।", "दर्ज पारिवारिक संबंधों की आनुवंशिक पुष्टि नहीं हुई है।"],
  ne: ["एक साझा अभिभावक भएको दाजु वा भाइ", "एक साझा अभिभावक भएकी दिदी वा बहिनी", "स्थान", "यो स्थानमा वंशाणुगत सर्ने सम्भावना छैन।", "अभिलेखमा रहेका पारिवारिक सम्बन्धको आनुवंशिक पुष्टि भएको छैन।"],
  ka: ["ნახევარძმა", "ნახევარდა", "პოზიცია", "ამ პოზიციაზე მემკვიდრეობით გადაცემა შეუძლებელია.", "დოკუმენტირებული ოჯახური კავშირები გენეტიკური დადასტურების გარეშე."],
  hy: ["Մեկ ընդհանուր ծնող ունեցող եղբայր", "Մեկ ընդհանուր ծնող ունեցող քույր", "Դիրք", "Այս դիրքում ժառանգական փոխանցում հնարավոր չէ։", "Փաստագրված ընտանեկան կապեր՝ առանց գենետիկական հաստատման։"],
  mn: ["Эцэг эсвэл эх нэгтэй ах, дүү", "Эцэг эсвэл эх нэгтэй эгч, дүү", "Байрлал", "Энэ байрлалд удамших боломжгүй.", "Генетикийн баталгаагүй, бүртгэгдсэн гэр бүлийн холбоо."],
  "zh-Hans": ["同父异母或同母异父的兄弟", "同父异母或同母异父的姐妹", "位置", "此位置没有可能的遗传传递方式。", "已记录的亲属关系，未经遗传学确认。"],
  ja: ["片親が共通する兄弟", "片親が共通する姉妹", "位置", "この位置で可能な遺伝の組み合わせはありません。", "記録された家族関係であり、遺伝学的な確認はされていません。"],
  ko: ["한쪽 부모가 같은 남자 형제", "한쪽 부모가 같은 여자 형제", "위치", "이 위치에서 가능한 유전 전달이 없습니다.", "유전적으로 확인되지 않은, 기록에 따른 가족 관계입니다."],
  id: ["Saudara laki-laki seayah atau seibu", "Saudara perempuan seayah atau seibu", "Posisi", "Tidak ada pewarisan yang mungkin pada posisi ini.", "Hubungan keluarga tercatat tanpa konfirmasi genetik."],
  ms: ["Saudara lelaki sebapa atau seibu", "Saudara perempuan sebapa atau seibu", "Kedudukan", "Tiada pewarisan yang mungkin pada kedudukan ini.", "Pertalian keluarga direkodkan tanpa pengesahan genetik."],
  vi: ["Anh/em trai cùng cha hoặc cùng mẹ", "Chị/em gái cùng cha hoặc cùng mẹ", "Vị trí", "Không có khả năng truyền alen tại vị trí này.", "Quan hệ gia đình được ghi nhận, chưa được xác nhận về mặt di truyền."],
  th: ["พี่ชายหรือน้องชายร่วมบิดาหรือมารดา", "พี่สาวหรือน้องสาวร่วมบิดาหรือมารดา", "ตำแหน่ง", "ไม่มีรูปแบบการถ่ายทอดที่เป็นไปได้ ณ ตำแหน่งนี้", "ความสัมพันธ์ในครอบครัวที่บันทึกไว้โดยยังไม่ได้ยืนยันทางพันธุกรรม"],
  fil: ["Kapatid na lalaki sa ama o ina", "Kapatid na babae sa ama o ina", "Posisyon", "Walang posibleng pagmamana sa posisyong ito.", "Naitalang ugnayang pampamilya na walang kumpirmasyong henetiko."],
  am: ["አንድ ወላጅ የሚጋራ ወንድም", "አንድ ወላጅ የምትጋራ እህት", "ቦታ", "በዚህ ቦታ ሊወረስ የሚችል የጂን ጥምረት የለም።", "በዘረመል ያልተረጋገጡ የተመዘገቡ የቤተሰብ ግንኙነቶች።"],
  sw: ["Kaka wa baba au mama mmoja", "Dada wa baba au mama mmoja", "Nafasi", "Hakuna urithishaji unaowezekana katika nafasi hii.", "Mahusiano ya familia yaliyoandikwa bila uthibitisho wa kijenetiki."],
  so: ["Walaal lab ah oo hal waalid la wadaaga", "Walaal dhedig ah oo hal waalid la wadaagta", "Boos", "Ma jiro gudbin hidde-side oo suurtagal ah booskan.", "Xiriirro qoys oo diiwaangashan balse aan hidde ahaan loo xaqiijin."],
  ha: ["Ɗan’uwa namiji ta uba ko uwa ɗaya", "’Yar’uwa ta uba ko uwa ɗaya", "Matsayi", "Babu yiwuwar gadon kwayar halitta a wannan matsayi.", "Dangantakar iyali da aka rubuta ba tare da tabbatarwa ta kwayoyin halitta ba."],
};

const corrections: Readonly<Record<string, Record<string, string>>> = {
  de: { "Save relationship path": "Verwandtschaftsweg speichern" },
  tr: {
    "Half-brother of": "Anne veya baba bir erkek kardeşi", "Half-sister of": "Anne veya baba bir kız kardeşi",
    "Family & transmission": "Aile ve kalıtım",
    "Calculation from two QC-occupied genotypes at the same autosomal position, also applicable to unrelated partners.":
      "Aynı otozomal konumdaki kalite kontrolünden geçmiş iki genotip kullanılır. Akraba olmayan ebeveynler için de geçerlidir.",
  },
  fil: { "Chromosome 1–22": "Kromosoma 1–22", Stepbrother: "Kapatid na lalaki sa bagong asawa ng magulang" },
  so: { "Chromosome 1–22": "Koromosoomka 1–22" },
};

export function familyMessages(language: string): Record<string, string> {
  const row = rows[language];
  if (!row) return {};
  if (row.length !== keys.length || row.some((value) => !value.trim())) {
    throw new Error("Incomplete family locale: " + language);
  }
  return { ...Object.fromEntries(keys.map((key, index) => [key, row[index]])), ...corrections[language] };
}
