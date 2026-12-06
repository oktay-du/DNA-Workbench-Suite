const keys = [
  "System theme", "Light theme", "Dark theme", "Classic workspace", "Saved AI context",
  "New note", "Save last exchange", "Use in the next local model answer",
  "Ask with sources", "Send to local AI", "Local AI status", "Delete selected entry?",
] as const;

// Preview-only labels. Common controls, workflow descriptions, and language
// metadata come from the same catalog as the classic workspace.
const rows: Readonly<Record<string, readonly string[]>> = {
  de: ["Systemdesign", "Hell", "Dunkel", "Klassischer Arbeitsbereich", "Gespeicherter KI-Kontext", "Neue Notiz", "Letzten Austausch speichern", "Für die nächste lokale KI-Antwort verwenden", "Frage mit Quellen beantworten", "An lokale KI senden", "Status der lokalen KI", "Ausgewählten Eintrag löschen?"],
  tr: ["Sistem teması", "Açık tema", "Koyu tema", "Klasik çalışma alanı", "Kaydedilen yapay zekâ bağlamı", "Yeni not", "Son konuşmayı kaydet", "Sonraki yerel yapay zekâ yanıtında kullan", "Kaynaklarla yanıtla", "Yerel yapay zekâya gönder", "Yerel yapay zekâ durumu", "Seçili kayıt silinsin mi?"],
  es: ["Tema del sistema", "Tema claro", "Tema oscuro", "Espacio de trabajo clásico", "Contexto de IA guardado", "Nueva nota", "Guardar el último intercambio", "Usar en la próxima respuesta de la IA local", "Responder con fuentes", "Enviar a la IA local", "Estado de la IA local", "¿Eliminar la entrada seleccionada?"],
  fr: ["Thème du système", "Thème clair", "Thème sombre", "Espace de travail classique", "Contexte IA enregistré", "Nouvelle note", "Enregistrer le dernier échange", "Utiliser pour la prochaine réponse de l’IA locale", "Répondre avec des sources", "Envoyer à l’IA locale", "État de l’IA locale", "Supprimer l’entrée sélectionnée ?"],
  pt: ["Tema do sistema", "Tema claro", "Tema escuro", "Área de trabalho clássica", "Contexto de IA guardado", "Nova nota", "Guardar a última conversa", "Usar na próxima resposta da IA local", "Responder com fontes", "Enviar à IA local", "Estado da IA local", "Eliminar a entrada selecionada?"],
  it: ["Tema di sistema", "Tema chiaro", "Tema scuro", "Area di lavoro classica", "Contesto IA salvato", "Nuova nota", "Salva l’ultimo scambio", "Usa nella prossima risposta dell’IA locale", "Rispondi con le fonti", "Invia all’IA locale", "Stato dell’IA locale", "Eliminare la voce selezionata?"],
  nl: ["Systeemthema", "Licht thema", "Donker thema", "Klassieke werkruimte", "Opgeslagen AI-context", "Nieuwe notitie", "Laatste gesprek opslaan", "Gebruiken in het volgende lokale AI-antwoord", "Antwoorden met bronnen", "Naar lokale AI sturen", "Status van lokale AI", "Geselecteerd item verwijderen?"],
  sv: ["Systemtema", "Ljust tema", "Mörkt tema", "Klassisk arbetsyta", "Sparad AI-kontext", "Ny anteckning", "Spara senaste utbytet", "Använd i nästa lokala AI-svar", "Svara med källor", "Skicka till lokal AI", "Status för lokal AI", "Ta bort den valda posten?"],
  el: ["Θέμα συστήματος", "Φωτεινό θέμα", "Σκούρο θέμα", "Κλασικός χώρος εργασίας", "Αποθηκευμένο πλαίσιο ΤΝ", "Νέα σημείωση", "Αποθήκευση τελευταίας συνομιλίας", "Χρήση στην επόμενη απάντηση της τοπικής ΤΝ", "Απάντηση με πηγές", "Αποστολή στην τοπική ΤΝ", "Κατάσταση τοπικής ΤΝ", "Διαγραφή της επιλεγμένης καταχώρισης;"],
  cs: ["Motiv systému", "Světlý motiv", "Tmavý motiv", "Klasický pracovní prostor", "Uložený kontext AI", "Nová poznámka", "Uložit poslední výměnu", "Použít v příští odpovědi místní AI", "Odpovědět se zdroji", "Odeslat místní AI", "Stav místní AI", "Smazat vybranou položku?"],
  ro: ["Tema sistemului", "Temă luminoasă", "Temă întunecată", "Spațiu de lucru clasic", "Context IA salvat", "Notă nouă", "Salvează ultimul schimb", "Folosește în următorul răspuns al IA locale", "Răspunde cu surse", "Trimite către IA locală", "Starea IA locale", "Ștergi intrarea selectată?"],
  hu: ["Rendszertéma", "Világos téma", "Sötét téma", "Klasszikus munkaterület", "Mentett MI-kontextus", "Új jegyzet", "Utolsó üzenetváltás mentése", "Használat a helyi MI következő válaszában", "Válasz forrásokkal", "Küldés a helyi MI-nek", "Helyi MI állapota", "Törli a kijelölt bejegyzést?"],
  pl: ["Motyw systemowy", "Jasny motyw", "Ciemny motyw", "Klasyczny obszar roboczy", "Zapisany kontekst AI", "Nowa notatka", "Zapisz ostatnią wymianę", "Użyj w następnej odpowiedzi lokalnej AI", "Odpowiedz ze źródłami", "Wyślij do lokalnej AI", "Stan lokalnej AI", "Usunąć wybrany wpis?"],
  uk: ["Системна тема", "Світла тема", "Темна тема", "Класичний робочий простір", "Збережений контекст ШІ", "Нова нотатка", "Зберегти останній обмін", "Використати в наступній відповіді локального ШІ", "Відповісти з джерелами", "Надіслати локальному ШІ", "Стан локального ШІ", "Видалити вибраний запис?"],
  ru: ["Системная тема", "Светлая тема", "Тёмная тема", "Классическое рабочее пространство", "Сохранённый контекст ИИ", "Новая заметка", "Сохранить последний обмен", "Использовать в следующем ответе локального ИИ", "Ответить с источниками", "Отправить локальному ИИ", "Состояние локального ИИ", "Удалить выбранную запись?"],
  ar: ["سمة النظام", "سمة فاتحة", "سمة داكنة", "مساحة العمل الكلاسيكية", "سياق الذكاء الاصطناعي المحفوظ", "ملاحظة جديدة", "حفظ آخر محادثة", "استخدامه في الرد التالي للذكاء الاصطناعي المحلي", "الإجابة مع ذكر المصادر", "إرسال إلى الذكاء الاصطناعي المحلي", "حالة الذكاء الاصطناعي المحلي", "هل تريد حذف العنصر المحدد؟"],
  fa: ["نمای سیستم", "نمای روشن", "نمای تیره", "فضای کاری کلاسیک", "زمینهٔ ذخیره‌شدهٔ هوش مصنوعی", "یادداشت جدید", "ذخیرهٔ آخرین گفتگو", "استفاده در پاسخ بعدی هوش مصنوعی محلی", "پاسخ با ذکر منابع", "ارسال به هوش مصنوعی محلی", "وضعیت هوش مصنوعی محلی", "ورودی انتخاب‌شده حذف شود؟"],
  ur: ["نظام کی تھیم", "روشن تھیم", "تاریک تھیم", "روایتی کام کی جگہ", "محفوظ کردہ مصنوعی ذہانت کا سیاق", "نیا نوٹ", "آخری گفتگو محفوظ کریں", "مقامی مصنوعی ذہانت کے اگلے جواب میں استعمال کریں", "ذرائع کے ساتھ جواب دیں", "مقامی مصنوعی ذہانت کو بھیجیں", "مقامی مصنوعی ذہانت کی حالت", "منتخب اندراج حذف کریں؟"],
  hi: ["सिस्टम थीम", "हल्की थीम", "गहरी थीम", "क्लासिक कार्यक्षेत्र", "सहेजा गया एआई संदर्भ", "नया नोट", "पिछली बातचीत सहेजें", "अगले स्थानीय एआई उत्तर में उपयोग करें", "स्रोतों के साथ उत्तर दें", "स्थानीय एआई को भेजें", "स्थानीय एआई की स्थिति", "चुनी हुई प्रविष्टि हटाएँ?"],
  ne: ["प्रणालीको थिम", "उज्यालो थिम", "गाढा थिम", "परम्परागत कार्यक्षेत्र", "सुरक्षित गरिएको एआई सन्दर्भ", "नयाँ नोट", "पछिल्लो संवाद सुरक्षित गर्नुहोस्", "स्थानीय एआईको अर्को उत्तरमा प्रयोग गर्नुहोस्", "स्रोतसहित उत्तर दिनुहोस्", "स्थानीय एआईमा पठाउनुहोस्", "स्थानीय एआईको स्थिति", "छानिएको प्रविष्टि मेटाउने?"],
  ka: ["სისტემის თემა", "ღია თემა", "მუქი თემა", "კლასიკური სამუშაო სივრცე", "AI-ის შენახული კონტექსტი", "ახალი ჩანაწერი", "ბოლო საუბრის შენახვა", "გამოყენება ლოკალური AI-ის შემდეგ პასუხში", "პასუხი წყაროებით", "ლოკალურ AI-ში გაგზავნა", "ლოკალური AI-ის სტატუსი", "წაიშალოს არჩეული ჩანაწერი?"],
  hy: ["Համակարգի թեմա", "Բաց թեմա", "Մուգ թեմա", "Դասական աշխատանքային տարածք", "ԱԲ-ի պահպանված համատեքստ", "Նոր նշում", "Պահպանել վերջին զրույցը", "Օգտագործել տեղային ԱԲ-ի հաջորդ պատասխանում", "Պատասխանել աղբյուրներով", "Ուղարկել տեղային ԱԲ-ին", "Տեղային ԱԲ-ի վիճակ", "Ջնջե՞լ ընտրված գրառումը։"],
  mn: ["Системийн загвар", "Цайвар загвар", "Бараан загвар", "Сонгодог ажлын талбар", "Хадгалсан хиймэл оюуны контекст", "Шинэ тэмдэглэл", "Сүүлийн яриаг хадгалах", "Дотоод хиймэл оюуны дараагийн хариултад ашиглах", "Эх сурвалжтай хариулах", "Дотоод хиймэл оюунд илгээх", "Дотоод хиймэл оюуны төлөв", "Сонгосон бичлэгийг устгах уу?"],
  "zh-Hans": ["跟随系统", "浅色主题", "深色主题", "经典工作区", "已保存的 AI 上下文", "新建笔记", "保存最近一次对话", "在下一次本地 AI 回答中使用", "回答并附上来源", "发送给本地 AI", "本地 AI 状态", "删除所选条目？"],
  ja: ["システムのテーマ", "ライトテーマ", "ダークテーマ", "クラシックワークスペース", "保存済みの AI コンテキスト", "新しいメモ", "直前のやり取りを保存", "次のローカル AI の回答で使う", "出典を添えて回答", "ローカル AI に送信", "ローカル AI の状態", "選択した項目を削除しますか？"],
  ko: ["시스템 테마", "밝은 테마", "어두운 테마", "클래식 작업 공간", "저장된 AI 컨텍스트", "새 메모", "마지막 대화 저장", "다음 로컬 AI 답변에 사용", "출처와 함께 답변", "로컬 AI에 보내기", "로컬 AI 상태", "선택한 항목을 삭제할까요?"],
  id: ["Tema sistem", "Tema terang", "Tema gelap", "Ruang kerja klasik", "Konteks AI tersimpan", "Catatan baru", "Simpan percakapan terakhir", "Gunakan dalam jawaban AI lokal berikutnya", "Jawab dengan sumber", "Kirim ke AI lokal", "Status AI lokal", "Hapus entri yang dipilih?"],
  ms: ["Tema sistem", "Tema cerah", "Tema gelap", "Ruang kerja klasik", "Konteks AI yang disimpan", "Nota baharu", "Simpan perbualan terakhir", "Gunakan dalam jawapan AI setempat yang seterusnya", "Jawab dengan sumber", "Hantar kepada AI setempat", "Status AI setempat", "Padam entri yang dipilih?"],
  vi: ["Giao diện hệ thống", "Giao diện sáng", "Giao diện tối", "Không gian làm việc cổ điển", "Ngữ cảnh AI đã lưu", "Ghi chú mới", "Lưu trao đổi gần nhất", "Dùng trong câu trả lời tiếp theo của AI cục bộ", "Trả lời kèm nguồn", "Gửi tới AI cục bộ", "Trạng thái AI cục bộ", "Xóa mục đã chọn?"],
  th: ["ธีมตามระบบ", "ธีมสว่าง", "ธีมมืด", "พื้นที่ทำงานแบบคลาสสิก", "บริบท AI ที่บันทึกไว้", "บันทึกใหม่", "บันทึกการสนทนาล่าสุด", "ใช้ในคำตอบถัดไปของ AI ในเครื่อง", "ตอบพร้อมแหล่งที่มา", "ส่งให้ AI ในเครื่อง", "สถานะ AI ในเครื่อง", "ลบรายการที่เลือกหรือไม่"],
  fil: ["Tema ng system", "Maliwanag na tema", "Madilim na tema", "Klasikong workspace", "Naka-save na konteksto ng AI", "Bagong tala", "I-save ang huling pag-uusap", "Gamitin sa susunod na sagot ng lokal na AI", "Sumagot nang may mga sanggunian", "Ipadala sa lokal na AI", "Katayuan ng lokal na AI", "Burahin ang napiling tala?"],
  am: ["የስርዓት ገጽታ", "ብሩህ ገጽታ", "ጨለማ ገጽታ", "ክላሲክ የሥራ ቦታ", "የተቀመጠ የAI አውድ", "አዲስ ማስታወሻ", "የመጨረሻውን ውይይት አስቀምጥ", "በሚቀጥለው የአካባቢ AI መልስ ተጠቀም", "ከምንጮች ጋር መልስ", "ወደ አካባቢ AI ላክ", "የአካባቢ AI ሁኔታ", "የተመረጠውን ግቤት ይሰረዝ?"],
  sw: ["Mandhari ya mfumo", "Mandhari angavu", "Mandhari meusi", "Eneo la kazi la kawaida", "Muktadha wa AI uliohifadhiwa", "Dokezo jipya", "Hifadhi mazungumzo ya mwisho", "Tumia katika jibu linalofuata la AI ya ndani", "Jibu kwa kutaja vyanzo", "Tuma kwa AI ya ndani", "Hali ya AI ya ndani", "Ufute ingizo lililochaguliwa?"],
  so: ["Muuqaalka nidaamka", "Muuqaal iftiin ah", "Muuqaal mugdi ah", "Goobta shaqada ee caadiga ah", "Macnaha guud ee AI ee la kaydiyey", "Qoraal cusub", "Kaydi wada hadalkii ugu dambeeyay", "U isticmaal jawaabta xigta ee AI-ga gudaha", "Ka jawaab adigoo xusaya ilaha", "U dir AI-ga gudaha", "Xaaladda AI-ga gudaha", "Ma tirtiraysaa gelinta la doortay?"],
  ha: ["Jigon tsarin", "Jigo mai haske", "Jigo mai duhu", "Wurin aiki na asali", "Bayanan mahallin AI da aka ajiye", "Sabon bayani", "Ajiye tattaunawa ta ƙarshe", "Yi amfani da shi a amsa ta gaba ta AI na gida", "Amsa tare da tushe", "Aika zuwa AI na gida", "Halin AI na gida", "A goge abin da aka zaɓa?"],
};

const specialistMessages: Readonly<Record<string, Record<string, string>>> = {
  de: {
    "Checked version": "Geprüfte Version",
    "Download size": "Downloadgröße",
    "The installed application version could not be verified.": "Die installierte App-Version konnte nicht überprüft werden.",
    "Update still running. Refresh status to continue watching.": "Das Update läuft noch. Aktualisiere den Status, um den Fortschritt weiter zu verfolgen.",
    "Application updates": "App-Updates",
    "Checking for updates…": "Updates werden geprüft …",
    "Include preview releases": "Vorabversionen einbeziehen",
    "Installed version": "Installierte Version",
    "Selected version": "Ausgewählte Version",
    "I confirm installing the selected version.": "Ich bestätige die Installation der ausgewählten Version.",
    "Install update": "Update installieren",
    "Installing the application update…": "App-Update wird installiert …",
    "Newer version available": "Eine neuere Version ist verfügbar.",
    "No newer stable release found": "Keine neuere stabile Version gefunden.",
    "No newer release found": "Keine neuere Version gefunden.",
    "Update installed. Restart DNA Workbench and its local service.": "Update installiert. Starte DNA Workbench und den lokalen Dienst neu.",
    "Chromosome complement": "Chromosomensatz",
    "Copy": "Kopieren",
    "Create an empty profile": "Leeres Profil erstellen",
    "Documented family relationships": "Dokumentierte Familienbeziehungen",
    "File too large.": "Die Datei ist zu groß.",
    "Move": "Verschieben",
    "Remove": "Entfernen",
    "Replace": "Ersetzen",
    "chromosomes": "Chromosomen",
  },
  tr: {
    "Checked version": "Denetlenen sürüm",
    "Download size": "İndirme boyutu",
    "The installed application version could not be verified.": "Yüklü uygulama sürümü doğrulanamadı.",
    "Update still running. Refresh status to continue watching.": "Güncelleme devam ediyor. İlerlemeyi izlemek için durumu yenileyin.",
    "Application updates": "Uygulama güncellemeleri",
    "Checking for updates…": "Güncellemeler denetleniyor…",
    "Include preview releases": "Önizleme sürümlerini dahil et",
    "Installed version": "Yüklü sürüm",
    "Selected version": "Seçili sürüm",
    "I confirm installing the selected version.": "Seçili sürümün yüklenmesini onaylıyorum.",
    "Install update": "Güncellemeyi yükle",
    "Installing the application update…": "Uygulama güncellemesi yükleniyor…",
    "Newer version available": "Daha yeni bir sürüm var.",
    "No newer stable release found": "Daha yeni bir kararlı sürüm bulunamadı.",
    "No newer release found": "Daha yeni bir sürüm bulunamadı.",
    "Update installed. Restart DNA Workbench and its local service.": "Güncelleme yüklendi. DNA Workbench'i ve yerel hizmeti yeniden başlatın.",
    "Chromosome complement": "Kromozom dizilimi",
    "Create an empty profile": "Boş profil oluştur",
    "Documented family relationships": "Belgelenmiş aile ilişkileri",
    "File too large.": "Dosya çok büyük.",
    "Remove": "Kaldır",
    "Replace": "Değiştir",
    "chromosomes": "kromozomlar",
  },
};

export function previewMessages(language: string): Record<string, string> {
  const row = rows[language];
  if (!row) return {};
  if (row.length !== keys.length || row.some((value) => !value.trim())) {
    throw new Error("Incomplete preview locale: " + language);
  }
  return { ...Object.fromEntries(keys.map((key, index) => [key, row[index]])), ...specialistMessages[language] };
}
