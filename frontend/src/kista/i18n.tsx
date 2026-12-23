/** English / Nepali UI text. Nepali strings are a draft for review by a native speaker in banking. */
import { createContext, useContext, useState, type ReactNode } from "react";

export type Lang = "en" | "ne";

const D = {
  app_tag: ["credit analyzer and instalment tracker", "कर्जा विश्लेषण र किस्ता ट्र्याकर"],
  login: ["Log in", "लग इन"], logout: ["Log out", "लग आउट"], signup: ["Create login", "लगइन बनाउनुहोस्"],
  email: ["Email", "इमेल"], password: ["Password", "पासवर्ड"], name: ["Name", "नाम"],
  have_login: ["Already have a login? Log in", "लगइन छ? लग इन गर्नुहोस्"], need_login: ["New here? Create a login", "नयाँ हो? लगइन बनाउनुहोस्"],
  no_role: ["Your login works, but no KistaSathi role is linked yet. Ask your bank manager to link it.", "तपाईंको लगइन चल्छ, तर KistaSathi भूमिका जोडिएको छैन। बैंक प्रबन्धकलाई जोड्न भन्नुहोस्।"],
  dashboard: ["Dashboard", "ड्यासबोर्ड"], new_application: ["New application", "नयाँ निवेदन"], monitoring: ["Monitoring", "अनुगमन"],
  rulebook: ["Rulebook", "नियम पुस्तिका"], my_loans: ["My loans", "मेरा कर्जा"], alerts: ["Alerts", "सूचना"], loans: ["Loans", "कर्जाहरू"],
  terms: ["Terms and consent", "सर्त र सहमति"], consent_first: ["Consent is recorded before any borrower data is entered.", "ऋणीको कुनै जानकारी राख्नुअघि सहमति लिइन्छ।"],
  consent_given_by: ["Consent given by (full name)", "सहमति दिने (पूरा नाम)"], method: ["How was consent given?", "सहमति कसरी दिइयो?"],
  signed_paper: ["Signed paper form", "हस्ताक्षरित कागज फारम"], in_app: ["In the app", "एपमा"],
  purposes: ["Purposes agreed", "सहमति दिइएका प्रयोजन"], record_consent: ["Record consent", "सहमति अभिलेख गर्नुहोस्"],
  credit_assessment: ["Credit assessment", "कर्जा मूल्याङ्कन"], loan_servicing: ["Loan servicing", "कर्जा सेवा"], cib_check: ["CIB check", "CIB जाँच"], reminders: ["Reminders", "सम्झना सूचना"],
  borrower: ["Borrower", "ऋणी"], borrowers: ["Borrowers", "ऋणीहरू"], full_name: ["Full name", "पूरा नाम"], dob: ["Date of birth (AD)", "जन्म मिति (ई.सं.)"],
  district: ["District (used only for hazard checks)", "जिल्ला (प्रकोप जाँचका लागि मात्र)"], occupation: ["Occupation", "पेशा"], sector: ["Sector", "क्षेत्र"],
  employment_end: ["Employment contract end", "रोजगारी सम्झौता समाप्ति"], visa_end: ["Visa / work permit end", "भिसा / श्रम स्वीकृति समाप्ति"], lease_end: ["Lease end", "भाडा सम्झौता समाप्ति"],
  example_record: ["Example record (not a real person)", "उदाहरण अभिलेख (वास्तविक व्यक्ति होइन)"], example: ["EXAMPLE", "उदाहरण"],
  save_borrower: ["Save borrower", "ऋणी सुरक्षित गर्नुहोस्"], choose_borrower: ["Choose borrower", "ऋणी छान्नुहोस्"], new_borrower: ["New borrower", "नयाँ ऋणी"],
  product: ["Loan type", "कर्जाको प्रकार"], home_first: ["First home", "पहिलो घर"], home_other: ["Other home", "अन्य घर"], vehicle: ["Vehicle", "सवारी"],
  working_capital: ["Working capital", "चालु पुँजी"], business_term: ["Business term loan", "व्यवसाय आवधिक कर्जा"], personal: ["Personal instalment", "व्यक्तिगत किस्ता"],
  amount: ["Loan amount (Rs)", "कर्जा रकम (रु)"], monthly_amount: ["Monthly amount (Rs)", "मासिक रकम (रु)"], amount_paid: ["Amount paid (Rs)", "तिरेको रकम (रु)"], guarantee_amount: ["Guarantee amount (Rs)", "जमानत रकम (रु)"], rate: ["Interest rate (% a year)", "ब्याजदर (% वार्षिक)"], term: ["Term (months)", "अवधि (महिना)"],
  property_value: ["Property value (Rs)", "सम्पत्तिको मूल्य (रु)"], floor_area: ["Floor area (sq ft)", "भुइँ क्षेत्रफल (वर्ग फिट)"],
  vehicle_kind: ["Vehicle type", "सवारीको प्रकार"], vehicle_value: ["Vehicle price (Rs)", "सवारीको मूल्य (रु)"], annual_sales: ["Annual sales (Rs)", "वार्षिक बिक्री (रु)"],
  manufacturing: ["Manufacturing business", "उत्पादनमूलक व्यवसाय"], application_date: ["Application date (AD)", "निवेदन मिति (ई.सं.)"],
  incomes: ["Income (monthly)", "आम्दानी (मासिक)"], add_income: ["Add income", "आम्दानी थप्नुहोस्"], kind: ["Kind", "प्रकार"], basis: ["Declared or verified", "घोषित वा प्रमाणित"],
  declared: ["Declared", "घोषित"], verified: ["Verified", "प्रमाणित"], seasonal: ["Seasonal months (e.g. 7,8)", "मौसमी महिना (जस्तै ७,८)"],
  salary: ["Salary", "तलब"], business: ["Business", "व्यवसाय"], remittance: ["Remittance", "विप्रेषण"], rental: ["Rental", "भाडा"], agriculture: ["Agriculture", "कृषि"], pension: ["Pension", "निवृत्तिभरण"], other: ["Other", "अन्य"],
  obligations: ["Existing instalments (monthly)", "हालका किस्ता (मासिक)"], add_obligation: ["Add instalment", "किस्ता थप्नुहोस्"], lender: ["Lender", "ऋणदाता"], source: ["Source", "स्रोत"],
  collateral: ["Collateral", "धितो"], add_collateral: ["Add collateral", "धितो थप्नुहोस्"], market_value: ["Market value (Rs)", "बजार मूल्य (रु)"], plot_ref: ["Plot / registration no.", "कित्ता / दर्ता नं."],
  guarantors: ["Guarantors", "जमानीहरू"], add_guarantor: ["Add guarantor", "जमानी थप्नुहोस्"],
  business_figures: ["Business figures (annual, Rs)", "व्यवसायका तथ्याङ्क (वार्षिक, रु)"], cash_for_debt: ["Cash available for debt (EBITDA)", "ऋण तिर्न उपलब्ध नगद (EBITDA)"],
  existing_debt_service: ["Existing annual debt payments", "हालको वार्षिक ऋण भुक्तानी"], current_assets: ["Current assets", "चालु सम्पत्ति"], current_liabilities: ["Current liabilities", "चालु दायित्व"],
  total_debt: ["Total debt", "कुल ऋण"], equity: ["Equity", "स्वपुँजी"], net_profit: ["Net profit", "खुद नाफा"],
  save_application: ["Save application", "निवेदन सुरक्षित गर्नुहोस्"], remove: ["Remove", "हटाउनुहोस्"],
  analysis: ["Analysis", "विश्लेषण"], outcome: ["Outcome", "नतिजा"], approve: ["Approve", "स्वीकृत"], refer: ["Refer", "पुनरावलोकन"], decline: ["Decline", "अस्वीकृत"],
  pass: ["Pass", "ठीक"], not_set: ["Not set", "तय छैन"], reasons: ["Reasons", "कारणहरू"], missing: ["Missing information", "नपुगेको जानकारी"], conflicts: ["Conflicting information", "बाझिएको जानकारी"],
  flags: ["Flags (never decide)", "सङ्केत (निर्णय गर्दैनन्)"], rules_applied: ["Rules applied", "लागू नियमहरू"], unverified: ["unverified", "अप्रमाणित"],
  emi: ["Monthly instalment (EMI)", "मासिक किस्ता (EMI)"], ltv: ["Loan-to-value", "कर्जा-मूल्य अनुपात"], dti: ["Debt-to-income", "ऋण-आम्दानी अनुपात"], counted_income: ["Counted income", "गणना गरिएको आम्दानी"],
  record_decision: ["Record decision", "निर्णय अभिलेख गर्नुहोस्"], recorded: ["Recorded", "अभिलेख भयो"], cib_entry: ["CIB and blacklist entry", "CIB र कालोसूची प्रविष्टि"],
  checked_on: ["Checked on (AD)", "जाँच मिति (ई.सं.)"], report_ref: ["CIB report reference", "CIB प्रतिवेदन सन्दर्भ"], cib_status: ["CIB result", "CIB नतिजा"], blacklist_status: ["Blacklist", "कालोसूची"],
  clear: ["Clear", "सफा"], adverse: ["Adverse", "प्रतिकूल"], not_found: ["Not found", "भेटिएन"], not_checked: ["Not checked", "जाँच भएको छैन"], not_listed: ["Not listed", "सूचीमा छैन"], listed: ["Listed", "सूचीमा छ"],
  save: ["Save", "सुरक्षित गर्नुहोस्"], manager_tools: ["Manager tools", "प्रबन्धक औजार"], max_safe: ["Maximum safe loan", "अधिकतम सुरक्षित कर्जा"], alternatives: ["Alternative offers", "वैकल्पिक प्रस्ताव"],
  stress: ["Stress test (does not decide)", "दबाब परीक्षण (निर्णय गर्दैन)"], trap: ["Instalment-trap rate", "किस्ता-पासो ब्याजदर"], realisable: ["Realisable collateral value", "प्राप्त हुन सक्ने धितो मूल्य"],
  documents: ["Documents to check next", "अब जाँच्नुपर्ने कागजात"], business_analysis: ["Business loan", "व्यवसाय कर्जा"], schedule: ["Instalment schedule", "किस्ता तालिका"],
  what_if: ["What if", "यदि"], run: ["Run", "चलाउनुहोस्"], memo: ["Credit memo", "कर्जा टिप्पणी"], print: ["Print", "प्रिन्ट"],
  override: ["Override", "निर्णय परिवर्तन"], override_reason: ["Reason (required)", "कारण (अनिवार्य)"], later_outcome: ["Later outcome", "पछिको नतिजा"],
  referrals: ["Referral queue", "पुनरावलोकन लाइन"], resolve: ["Resolve", "टुङ्ग्याउनुहोस्"], rationale: ["Rationale", "आधार"], open: ["Open", "खुला"], resolved: ["Resolved", "टुङ्गिएको"],
  statement: ["Bank statement (CSV)", "बैंक विवरण (CSV)"], upload: ["Analyse", "विश्लेषण गर्नुहोस्"], disburse: ["Record disbursement", "कर्जा वितरण अभिलेख"],
  disbursed_on: ["Disbursed on (AD)", "वितरण मिति (ई.सं.)"], first_due: ["First due date (AD)", "पहिलो किस्ता मिति (ई.सं.)"],
  balance: ["Balance", "बाँकी"], next_due: ["Next instalment", "अर्को किस्ता"], due_date: ["Due date", "तिर्ने मिति"], instalment: ["Instalment", "किस्ता"],
  principal: ["Principal", "साँवा"], interest: ["Interest", "ब्याज"], state: ["Status", "स्थिति"], paid: ["Paid", "तिरिएको"], pending: ["Pending check", "जाँच बाँकी"], due: ["Due", "तिर्न बाँकी"], overdue: ["Overdue", "भाखा नाघेको"],
  confirm_payment: ["I have paid this instalment", "मैले यो किस्ता तिरें"], paid_on: ["Paid on (AD)", "तिरेको मिति (ई.सं.)"], reference: ["Receipt / reference", "रसिद / सन्दर्भ"],
  no_money: ["No money moves in this app. Pay at the bank; then confirm here and the bank checks it.", "यो एपबाट पैसा सर्दैन। बैंकमा तिर्नुहोस्; त्यसपछि यहाँ पुष्टि गर्नुहोस्, बैंकले जाँच्छ।"],
  prepay: ["Prepayment savings", "अग्रिम भुक्तानी बचत"], lump_sum: ["Lump sum (Rs)", "एकमुष्ट रकम (रु)"], keep_inst: ["Keep instalment, finish early", "किस्ता उही, छिटो सकिने"], keep_term: ["Keep end date, lower instalment", "अवधि उही, किस्ता घट्ने"],
  months_saved: ["months saved", "महिना बचत"], interest_saved: ["interest saved", "ब्याज बचत"], verify: ["Verify", "प्रमाणित"], reject: ["Reject", "अस्वीकार"],
  overdue_dash: ["Overdue and provision", "भाखा नाघेका र नोक्सानी व्यवस्था"], early_warning: ["Early warning", "पूर्वचेतावनी"], concentration: ["Concentration", "केन्द्रीकरण"],
  evergreening: ["Evergreening", "एभरग्रिनिङ"], network: ["Guarantor and collateral network", "जमानी र धितो सञ्जाल"], hazards: ["Flood, landslide and seasonal income", "बाढी, पहिरो र मौसमी आम्दानी"],
  add_hazard: ["Add hazard entry", "प्रकोप प्रविष्टि थप्नुहोस्"], months: ["Months (1-12, comma separated)", "महिना (१-१२, अल्पविरामले छुट्याएर)"], level: ["Level", "स्तर"], source_note: ["Source note", "स्रोत टिप्पणी"],
  impact: ["Which files does a rule change affect?", "नियम परिवर्तनले कुन फाइलमा असर गर्छ?"], rule_path: ["Rule", "नियम"], new_value: ["New value", "नयाँ मान"], check_impact: ["Check impact", "असर हेर्नुहोस्"],
  loading: ["Loading…", "लोड हुँदैछ…"], applications: ["Applications", "निवेदनहरू"], linked: ["Linked", "जोडिएको"], loan_no: ["Loan", "कर्जा"],
  show_all: ["Show all instalments", "सबै किस्ता देखाउनुहोस्"], show_less: ["Show fewer", "कम देखाउनुहोस्"], warning: ["Warning", "चेतावनी"], red: ["Urgent", "जरुरी"], reminder: ["Reminder", "सम्झना"],
  high: ["High", "उच्च"], medium: ["Medium", "मध्यम"], low: ["Low", "न्यून"], info: ["Info", "जानकारी"], nothing: ["Nothing to show.", "देखाउन केही छैन।"], rate_changes: ["Rate change", "ब्याजदर परिवर्तन"], loan_use: ["Use of loan money", "कर्जा रकमको प्रयोग"],
  link_login: ["Link borrower login (email)", "ऋणीको लगइन जोड्नुहोस् (इमेल)"], bs: ["BS", "वि.सं."], ad: ["AD", "ई.सं."],
  disclaimer: ["Decision support only: rules and calculations, no statistical default prediction. NRB values are unverified; a manager decides. No regulatory compliance is claimed.",
               "निर्णय सहयोग मात्र: नियम र हिसाब, तथ्याङ्कीय भविष्यवाणी होइन। NRB मानहरू अप्रमाणित छन्; निर्णय प्रबन्धकले गर्छन्। नियामक अनुपालन दाबी गरिँदैन।"],
} as const;

export type Key = keyof typeof D;
const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: "en", setLang: () => {} });

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>("en");
  return <Ctx.Provider value={{ lang, setLang }}>{children}</Ctx.Provider>;
}

export function useLang() {
  const { lang, setLang } = useContext(Ctx);
  const t = (k: Key | string) => (k in D ? D[k as Key][lang === "en" ? 0 : 1] : k);
  /** Pick the API's en/ne text pair. */
  const pick = (o: { en?: string; ne?: string } | null | undefined) => (o ? (lang === "ne" ? o.ne ?? o.en : o.en) ?? "" : "");
  return { lang, setLang, t, pick };
}
