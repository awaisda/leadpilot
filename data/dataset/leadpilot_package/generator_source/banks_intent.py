# -*- coding: utf-8 -*-
"""Hand-written phrase banks. CORE sentences are property-neutral, city-neutral, number-free and urgency-neutral on purpose:
every label-bearing fact (property, urgency, bill, kW, city) is added by a separate slot so labels are exact."""

CORE = {
# ------------------------------------------------------------------ PURCHASE
"purchase": {
"roman_ur": [
 "solar lagwana hai", "mujhe solar system lagwana hai", "mein solar lagwana chahta hun", "hum solar lagwana chahte hain",
 "solar panels lagwane hain", "solar install karwana hai", "solar system install karwana chahta hun",
 "ab solar lagwane ka faisla kar liya hai", "bill se tang aa gaye hain, solar lagwana hai",
 "bijli ke bill se jaan chhurani hai, isliye solar lagwana hai", "load shedding ne tang kar diya hai, solar system lagwana hai",
 "hybrid solar system lagwana hai", "on grid solar lagwana hai net metering ke sath", "net metering wala solar chahiye mujhe",
 "solar pe shift hona chahta hun", "solar lagwa lein ge, aap installation kar dein ge?", "kya aap solar lagate hain? mujhe lagwana hai",
 "mujhe solar chahiye installation ke sath", "solar panels aur inverter lagwane hain", "battery wala solar system lagwana hai",
 "hum solar pe jana chahte hain, aap ki company se lagwana hai", "mere dost ne aap se solar lagwaya tha, mein bhi lagwana chahta hun",
 "solar lagwane ka pakka irada hai", "mein ne solar lagwana hai, bata dein kaise proceed karna hai", "solar ka kaam karwana hai, kab shuru ho sakta hai?",
 "solar system buy karna hai", "solar panel lene hain", "humne decide kar liya hai ke solar lagwana hai", "bhai solar lagwana hai guide kar do",
 "solar lgwana hai", "mjhe solar system lagwana hai", "solar lagwani h", "solar install krwana h", "main solar lagwana chahti hun",
 "solar lagwane mein help karein", "aap ke saath solar ka order dena chahta hun", "pura system lagwana hai panels inverter sab kuch",
 "solar ka order book karna hai", "mujhe solar lagwana hai please contact karein", "solar laga dein humare liye", "solar system order karna chahte hain",
 "ek acha sa solar system lagwana hai", "solar lagwana hai, aap ki taraf se kya process hoga?", "solar pe chalna hai ab, bohat ho gaya bill",
 "online aap ka kaam dekha, solar lagwana hai", "solar panels lagwa kar bijli ka masla khatam karna hai"],
"en": [
 "I want to install solar panels", "I want to get a solar system installed", "We are planning to go solar", "Looking to install a solar system",
 "I need a solar installation done", "Interested in buying a solar system", "I would like to switch to solar",
 "We want to install solar and cut our electricity bill", "Need solar panels installed, please let me know how to proceed",
 "I have decided to go for solar", "Please help me set up a solar system", "I'm interested in a net metering solar setup",
 "Want to get a hybrid solar system with battery backup", "I want to install an on-grid solar system", "I am ready to go ahead with a solar installation",
 "Fed up with load shedding and high bills, want to install solar", "Planning to buy solar panels and an inverter",
 "Do you install solar systems? I want one installed", "We want to move to solar energy", "Looking for a company to install solar for us",
 "I need to get solar installed", "Our family wants to go solar", "Hello I want solar system", "i want to buy solar", "need solar system installed",
 "I would like to place an order for a solar system", "I want to book a solar installation", "We are looking to purchase a solar power system",
 "Please let me know how we can get solar installed with your company", "We'd like to proceed with a solar installation",
 "I saw your work online and want to get solar installed", "A friend recommended you, I want to get solar fitted", "Want to buy complete solar system with installation",
 "I'm ready to order solar panels, what are the next steps?", "We have decided to switch to solar power", "I wish to install a solar power plant"],
"ur": [
 "میں سولر لگوانا چاہتا ہوں", "مجھے سولر سسٹم لگوانا ہے", "ہم سولر لگوانا چاہتے ہیں", "سولر پینل لگوانے ہیں", "سولر انسٹال کروانا ہے",
 "بجلی کے بل سے تنگ آ گئے ہیں، سولر لگوانا ہے", "لوڈ شیڈنگ سے تنگ ہیں، سولر سسٹم لگوانا ہے", "ہائبرڈ سولر سسٹم لگوانا ہے",
 "نیٹ میٹرنگ والا سولر لگوانا ہے", "میں سولر پر شفٹ ہونا چاہتا ہوں", "سولر لگوانے کا پکا ارادہ ہے", "بیٹری والا سولر سسٹم چاہیے",
 "سولر پینل اور انورٹر لگوانے ہیں", "ہم نے سولر لگوانے کا فیصلہ کر لیا ہے", "آپ سولر لگاتے ہیں؟ مجھے لگوانا ہے", "میں سولر لگوانا چاہتی ہوں",
 "سولر کا کام کروانا ہے", "مجھے سولر چاہیے انسٹالیشن کے ساتھ", "میرے دوست نے آپ سے سولر لگوایا تھا، میں بھی لگوانا چاہتا ہوں", "سولر خریدنا ہے",
 "ہمیں سولر سسٹم لگوانا ہے براہ کرم رہنمائی کریں", "سولر کا آرڈر دینا چاہتا ہوں", "مکمل سولر سسٹم لگوانا ہے پینل انورٹر سب کچھ",
 "آپ کا کام دیکھا ہے، سولر لگوانا ہے", "اب سولر پر ہی جانا ہے، بل نے تنگ کر دیا ہے"],
},
# ------------------------------------------------------------------ QUOTE REQUEST
"quote_request": {
"roman_ur": [
 "solar ka rate bata dein", "price bata dein please", "quotation bhej dein", "mujhe quotation chahiye", "estimate bhej dijiye",
 "solar system ka kharcha kitna aye ga", "kitne ka paray ga solar system", "complete package ka rate bata dein installation ke sath",
 "rates share kar dein", "solar ki qeemat kya hai", "total cost kya ho gi", "kitne mein lag jaye ga", "site visit karke quotation de dein",
 "price list bhej dein", "per kw ka rate kya chal raha hai", "rate kya hai solar ka", "kia rate chal raha hai aj kal",
 "panels aur inverter ki alag alag price bata dein", "installment pe milta hai? rate bata dein", "emi plan hai? price kitni hogi",
 "quotation WhatsApp kar dein", "mujhe price chahiye bas", "batain solar kitne ka lagta hai", "cost batao", "rates kya hain",
 "net metering ke sath total kitna kharcha hoga", "hybrid system ka price kya hai", "battery ke sath aur battery ke baghair dono ka rate bata dein",
 "discount milega? quotation chahiye", "quote chahiye", "kia aap free quotation dete hain", "free site survey aur quotation chahiye",
 "kam az kam rate to bata dein", "different brands ke rates bhej dein", "aap ka best price kya hoga", "pehle rate bata dein phir baat karte hain",
 "ek detailed quotation chahiye jisme brands likhe hon", "package rates bata dein", "mujhe rate list chahiye solar ki", "total estimate chahiye installation samet",
 "price kya chal rahi hai solar ki", "mehrbani kar ke quotation email kar dein", "kitna paisa lagega solar mein", "panel ka rate aur inverter ka rate alag bata dein"],
"en": [
 "Please send me a quotation", "Kindly share the price for a solar system", "What is the cost of a solar system?", "How much would it cost to install solar?",
 "Can you send an estimate?", "I need a quote for solar panels", "Please share your rates", "What are your rates per kW?", "Could you send a price list?",
 "Please quote for a complete solar package including installation", "What is the price for a hybrid system with battery?", "Send me a quote on WhatsApp please",
 "Looking for pricing on solar systems", "can u share rates?", "need quotation", "What would be the total cost with net metering?",
 "Do you offer installments? Please share the prices", "Kindly arrange a site visit and send a quotation", "How much for a complete solar setup?",
 "Please provide a detailed quotation with panel and inverter brands", "I'd like a price quote", "Whats the price of solar system", "Kindly send your best price",
 "Can I get a quotation for solar installation?", "Please let me know the cost", "I want to know the rates for solar panels", "Can you give me a rough estimate?",
 "Requesting a quotation for a solar system", "how much will it cost me", "Please send rate list", "Pricing for on-grid vs hybrid please",
 "Could you email me a detailed quotation?", "What is your package price including installation and net metering?", "Please share a competitive quote",
 "I need the price breakdown for panels, inverter and installation", "What discount can you offer on a full system?"],
"ur": [
 "قیمت بتا دیں", "کوٹیشن بھیج دیں", "سولر کا ریٹ کیا ہے؟", "مجھے کوٹیشن چاہیے", "سائٹ وزٹ کر کے کوٹیشن دے دیں", "کل خرچہ کتنا آئے گا؟",
 "سولر سسٹم کتنے کا پڑے گا؟", "پینل اور انورٹر کی الگ الگ قیمت بتائیں", "مکمل پیکج کا ریٹ بتائیں", "قسطوں پر مل جاتا ہے؟ قیمت بتائیں",
 "ریٹ لسٹ بھیج دیں", "ہائبرڈ سسٹم کی قیمت کیا ہے", "فی کلو واٹ ریٹ کیا چل رہا ہے؟", "اندازہ لگا کر بھیج دیں", "نیٹ میٹرنگ کے ساتھ قیمت کیا ہوگی",
 "آپ کا بہترین ریٹ کیا ہوگا؟", "ایک تفصیلی کوٹیشن چاہیے جس میں برانڈ لکھے ہوں", "واٹس ایپ پر کوٹیشن بھیج دیں", "سولر لگوانے میں کتنا پیسہ لگے گا؟",
 "مفت سائٹ سروے اور کوٹیشن چاہیے", "انسٹالیشن سمیت کل لاگت بتائیں", "پہلے ریٹ بتا دیں پھر بات کرتے ہیں"],
},
# ------------------------------------------------------------------ INFO ONLY
"info_only": {
"roman_ur": [
 "net metering kaise hoti hai?", "solar kaise kaam karta hai?", "kya solar se AC chal sakta hai?", "solar panels ki life kitni hoti hai?",
 "kya raat ko bhi solar se bijli milti hai?", "hybrid aur on grid mein kya farq hai?", "battery wala system kitni der chalta hai?",
 "kya baarish mein panel kaam karte hain?", "solar panels ki warranty kitni hoti hai?", "net metering ka process kya hai?",
 "kya solar lagwane ke baad bill zero ho jata hai?", "panels kitni jagah lete hain?", "solar lagane ke liye kya kya documents chahiye hote hain?",
 "kya WAPDA ko bijli wapis bech sakte hain?", "mono aur poly panel mein kya farq hai?", "kya solar se fridge aur pankhe chal jate hain?",
 "inverter kitne saal chalta hai?", "solar ke baare mein maloomat chahiye", "sirf information chahiye solar ki", "mujhe samajh nahi aa raha on grid ya hybrid, samjha dein",
 "kya panels ki safai karni parti hai?", "solar mein kaun si battery behtar hoti hai?", "installation mein kitni dair lagti hai?",
 "net metering ke liye NEPRA ka kya process hai?", "kya solar sardiyon mein bhi chalta hai?", "dhoop na ho to system ka kya hota hai?",
 "ek panel se roz kitni bijli banti hai?", "solar ka fayda kya hai?", "solar system ki maintenance kya hoti hai?", "aap kon kon se brands lagate hain?",
 "kya tubewell solar pe chal sakta hai?", "solar subsidy ya government scheme koi hai?", "kya solar lagwane se ghar ki chhat ko nuksan hota hai?",
 "meter reverse kaise hota hai net metering mein?", "on grid system load shedding mein kaam karta hai ya nahi?", "solar details chahiye bas",
 "kya inverter aur UPS mein farq hai?", "mujhe solar ke baare mein samjhana hai kaise lagta hai", "solar panel kitne watt ke aate hain market mein?"],
"en": [
 "How does net metering work?", "How long do solar panels last?", "Can solar panels run an AC during the day?", "What is the difference between on-grid and hybrid systems?",
 "Do solar panels work on cloudy days?", "Is net metering available in Pakistan?", "How much roof space does a solar system need?", "What is the warranty on solar panels?",
 "Will my electricity bill become zero with solar?", "Can I sell extra electricity back to the grid?", "How does a solar inverter work?", "How often do panels need cleaning?",
 "Which is better, mono or poly panels?", "What documents are needed for net metering?", "Does solar work at night with batteries?", "How many hours do batteries last?",
 "Can I run my fridge and fans on solar?", "I would like some information about solar energy", "Just need some details about how solar works",
 "What maintenance does a solar system need?", "How long does installation take?", "What brands of panels do you use?", "Are solar panels worth it in Pakistan?",
 "What happens during load shedding with an on-grid system?", "Is solar safe for the house roof?", "How much electricity does one kW generate in a day?",
 "What is the process to apply for net metering?", "Can solar run a water pump?", "Is there any subsidy on solar panels?", "What is the lifespan of a solar battery?",
 "Do you also provide after sales service?", "Can you explain the difference between string and micro inverters?", "Do panels lose efficiency over time?",
 "What is a hybrid inverter?", "Just want to understand how solar works before deciding anything"],
"ur": [
 "نیٹ میٹرنگ کیسے ہوتی ہے؟", "سولر کیسے کام کرتا ہے؟", "کیا سولر سے اے سی چل سکتا ہے؟", "سولر پینل کی لائف کتنی ہوتی ہے؟", "کیا رات کو بھی سولر سے بجلی ملتی ہے؟",
 "ہائبرڈ اور آن گرڈ میں کیا فرق ہے؟", "سولر پینل کی وارنٹی کتنی ہوتی ہے؟", "کیا سولر لگوانے کے بعد بل ختم ہو جاتا ہے؟", "بیٹری کتنی دیر چلتی ہے؟",
 "کیا بارش میں پینل کام کرتے ہیں؟", "سولر کے بارے میں معلومات چاہیے", "نیٹ میٹرنگ کا طریقہ کار کیا ہے؟", "پینل کی صفائی کتنی بار کرنی پڑتی ہے؟",
 "کیا فریج اور پنکھے سولر پر چل جاتے ہیں؟", "سولر سسٹم کی دیکھ بھال کیا ہوتی ہے؟", "کیا اضافی بجلی واپڈا کو بیچ سکتے ہیں؟", "سولر پینل کتنی جگہ لیتے ہیں؟",
 "کیا ٹیوب ویل سولر پر چل سکتا ہے؟", "سولر کے فائدے کیا ہیں؟", "انورٹر کتنے سال چلتا ہے؟", "سولر سسٹم لگنے میں کتنا وقت لگتا ہے؟", "کیا سولر پر کوئی سرکاری سبسڈی ہے؟"],
},
# ------------------------------------------------------------------ SUPPORT / COMPLAINT (existing system)
"support_complaint": {
"roman_ur": [
 "aap ne jo system lagaya tha uska inverter band ho gaya hai", "mere panels se bijli kam ban rahi hai", "installation ke baad meter reading galat aa rahi hai",
 "inverter pe error aa raha hai, technician bhejein", "system kaam nahi kar raha", "net meter abhi tak nahi laga halan ke payment kar di thi",
 "aap ki team ne kaam adhoora chhor diya hai", "panels mein se ek toot gaya hai, warranty claim karna hai", "app mein generation ka data nahi aa raha",
 "battery bohat tezi se khatam ho jati hai installation ke baad se", "mere system ki warranty ka masla hai", "aap ke engineer ne wada kiya tha lekin koi nahi aya",
 "wiring ka kaam theek nahi hua, spark aa raha hai", "inverter bohat garam ho kar band ho jata hai", "panels par daagh aa gaye hain",
 "system lagne ke baad bhi bill kam nahi hua", "complaint karni hai apni installation ki", "service chahiye mere system ki",
 "aap ki company ne jo panels lagaye woh kharab nikle", "aap log reply nahi kar rahe, kaam abhi tak pending hai", "mere system ki generation pehle se aadhi reh gayi hai",
 "after sales service bohat buri hai", "inverter ki warranty claim karwana hai", "net metering file ka kya hua, 4 mahine ho gaye", "panels ki mounting dheeli ho gayi hai",
 "ground fault ka alarm aa raha hai", "system baar baar trip ho jata hai", "aap ne jo battery di thi woh chal nahi rahi", "technician ne kaam ke baad safai nahi ki aur wire latak rahi hai",
 "last saal system lagaya tha ab inverter display band hai", "meri complaint ka koi jawab nahi aya abhi tak", "meter ne units export karna band kar diye hain",
 "system ne chalna band kar diya hai mujhe madad chahiye", "jo installation hui usme leakage ho rahi hai chhat se", "monitoring app login nahi ho raha mere system ka"],
"en": [
 "My solar inverter stopped working", "The panels you installed are producing very little power", "The net meter reading is wrong after your installation",
 "I have a complaint about my solar system", "Your team has not completed the work yet", "Inverter is showing an error code", "Need a technician for my system",
 "I want to claim the warranty on a panel", "App is not showing generation data since installation", "Battery drains very quickly after installation",
 "System keeps tripping", "Still waiting for net metering after payment", "Your engineer promised to visit but nobody came", "One of the panels is cracked",
 "The wiring work has problems and there are sparks", "My bill has not reduced even after installing solar", "No response from your support team",
 "Inverter is overheating and shutting down", "Poor after-sales service", "Please send someone to check my system", "The system you installed last year is not working properly",
 "Water is leaking through the roof where the panels were mounted", "My generation dropped to half of what it was", "I paid in full but the installation is still incomplete",
 "The monitoring app shows offline all the time", "Your technician left cables hanging after the work", "Need warranty support for my inverter", "The battery you supplied is not holding charge"],
"ur": [
 "آپ نے جو سسٹم لگایا تھا اس کا انورٹر بند ہو گیا ہے", "میرے پینل سے بجلی کم بن رہی ہے", "انسٹالیشن کے بعد میٹر ریڈنگ غلط آ رہی ہے", "میرا سسٹم کام نہیں کر رہا، شکایت ہے",
 "انورٹر پر ایرر آ رہا ہے ٹیکنیشن بھیجیں", "نیٹ میٹر ابھی تک نہیں لگا حالانکہ ادائیگی کر دی تھی", "آپ کی ٹیم نے کام ادھورا چھوڑ دیا ہے", "پینل ٹوٹ گیا ہے وارنٹی کلیم کرنا ہے",
 "ایپ میں جنریشن کا ڈیٹا نہیں آ رہا", "بیٹری بہت جلد ختم ہو جاتی ہے", "آپ کے انجینئر نے وعدہ کیا تھا مگر کوئی نہیں آیا", "تاروں میں سے چنگاریاں نکل رہی ہیں",
 "سولر لگوانے کے بعد بھی بل کم نہیں ہوا", "آپ کی سروس بہت خراب ہے", "میرے سسٹم کی جنریشن آدھی رہ گئی ہے", "انورٹر کی وارنٹی کلیم کروانی ہے",
 "چھت سے پانی ٹپک رہا ہے جہاں پینل لگے ہیں", "سسٹم بار بار ٹرپ ہو جاتا ہے", "میری شکایت کا ابھی تک کوئی جواب نہیں آیا"],
},
# ------------------------------------------------------------------ PARTNERSHIP / VENDOR / JOBS
"partnership_vendor": {
"roman_ur": [
 "mujhe job chahiye aap ki company mein", "hum solar panels ke supplier hain, partnership karna chahte hain", "dealership ke liye baat karni hai",
 "hamari company inverters ki distributor hai", "hamare paas electricians ki team hai, kaam chahiye", "vendor registration kaise hogi?",
 "mein electrical engineer hun, job ke liye cv bhejna hai", "internship ke liye apply karna hai", "installer ke taur par aap ke saath kaam karna chahta hun",
 "hum digital marketing karte hain, aap ki company ke liye kaam kar sakte hain", "labour contractor hun, installation ka kaam chahiye",
 "hum mounting structures banate hain, aap ko supply karna chahte hain", "sales representative ki koi jagah khali hai?", "apna product dikhana hai aap ko, cables ka",
 "franchise ke liye kya shara'it hain?", "commission pe leads dene ke liye tayyar hun", "hum bulk mein panels bech sakte hain, aap se business karna hai",
 "meri website banane ki service hai, aap ko chahiye?", "diploma electrical ka hai, koi position hai?", "tender ke liye partner chahiye",
 "hum solar mounting ka kaam karte hain, subcontract chahiye", "business collaboration ka soch rahe hain", "fresh graduate hun, solar company mein kaam karna hai",
 "hum battery ke wholesale dealer hain, rates share karna chahte hain", "aap ko marketing ya video ads chahiye to humari agency se baat karein",
 "reseller banna chahta hun aap ka", "technician ki position ke liye apply karna hai", "hamari company ke paas panel cleaning ki machines hain"],
"en": [
 "I am looking for a job at your company", "We are a solar panel supplier interested in partnering with you", "Do you hire solar engineers?",
 "We offer installation labour for solar projects", "Our company is an inverter distributor looking for a dealership", "I'd like to register as a vendor",
 "Would you be interested in our SEO services?", "We provide cable and mounting structures, can we meet?", "Are there openings for sales executives?",
 "Sending my CV for an internship", "We are a digital marketing agency", "interested in becoming your reseller", "I run a team of electricians looking for subcontract work",
 "Can we discuss a business collaboration?", "We can supply batteries at wholesale rates", "Looking for franchise opportunities", "I want to apply for a technician position",
 "We provide leads for solar companies for a fee", "Do you need freelance installers?", "We manufacture panel cleaning equipment and would like to supply you",
 "Fresh engineering graduate looking for an opportunity in your company", "We would like to offer you our CRM software", "Please share your procurement contact so we can pitch our products",
 "We are looking for a distribution partnership in Punjab", "I am a freelance designer, do you need branding or logo work?"],
"ur": [
 "مجھے آپ کی کمپنی میں نوکری چاہیے", "ہم سولر پینل سپلائی کرتے ہیں، شراکت داری چاہتے ہیں", "ڈیلرشپ کے لیے بات کرنی ہے", "ہماری کمپنی انورٹر ڈسٹری بیوٹر ہے",
 "ہمارے پاس الیکٹریشنز کی ٹیم ہے، کام چاہیے", "وینڈر رجسٹریشن کیسے ہوگی؟", "میں الیکٹریکل انجینئر ہوں، نوکری کے لیے سی وی بھیجنا ہے", "انٹرن شپ کے لیے اپلائی کرنا ہے",
 "ہم ڈیجیٹل مارکیٹنگ کرتے ہیں، آپ کی کمپنی کے لیے کام کر سکتے ہیں", "میں لیبر ٹھیکیدار ہوں، انسٹالیشن کا کام چاہیے", "کیا آپ کے ہاں سیلز کی کوئی جگہ خالی ہے؟",
 "ہم بیٹری کے ہول سیل ڈیلر ہیں، ریٹ شیئر کرنا چاہتے ہیں", "فرنچائز کی شرائط کیا ہیں؟", "میں آپ کا ری سیلر بننا چاہتا ہوں", "ٹیکنیشن کی پوسٹ کے لیے اپلائی کرنا ہے"],
},
# ------------------------------------------------------------------ IRRELEVANT
"irrelevant": {
"roman_ur": [
 "wrong number sorry", "galat number lag gaya", "kya haal hai", "aaj ka match kaun jeeta", "mujhe ek phone chahiye", "kya aap ke paas furniture hai?",
 "bijli kab aaye gi mere area mein?", "mujhe loan chahiye", "mujhe doctor ka number chahiye", "AC repair karte hain aap?", "ghar kiraye pe chahiye",
 "aaj mausam kaisa hai", "salam kese ho", "mobile load karwana hai", "aap kon bol rahe hain?", "mujhe car chahiye", "taxi chahiye", "pizza order karna hai",
 "result kab aye ga", "paani ka tanker chahiye", "plumber chahiye", "kiya aap ke paas laptops hain", "mujhe passport banwana hai kaise banta hai", "sorry yeh message kisi aur ko bhejna tha",
 "bhai tumhara number kahan se mila mujhe", "mujhe shadi ka hall book karna hai", "mere bachon ke liye school chahiye", "kia yeh kisi hospital ka number hai"],
"en": [
 "Wrong number, sorry", "Hello, how are you?", "Do you sell laptops?", "What is the weather today?", "Who won the cricket match?", "I need a plumber",
 "Looking for a house on rent", "Is this the number for the pizza shop?", "Can you fix my AC?", "Where can I recharge my mobile?", "Do you do car insurance?",
 "I'd like to order biryani", "How do I renew my passport?", "Sorry, I sent this to the wrong contact", "Do you sell mobile phones?", "What time does the bank open?",
 "I need a taxi to the airport", "Can you recommend a good dentist?", "Is this the school admission office?", "Looking for tuition teachers for my kids"],
"ur": [
 "رانگ نمبر معذرت", "کیا حال ہے", "آج میچ کون جیتا؟", "آپ کے پاس فرنیچر ہے؟", "مجھے موبائل چاہیے", "بجلی کب آئے گی؟", "پلمبر چاہیے", "کرائے پر گھر چاہیے",
 "مجھے قرضہ چاہیے", "یہ کس کا نمبر ہے؟", "آج موسم کیسا ہے", "میں نے غلط نمبر پر میسج کر دیا", "ٹیکسی چاہیے", "مجھے ڈاکٹر کا نمبر چاہیے", "بچوں کے لیے ٹیوشن ٹیچر چاہیے"],
},
}

# --------------------------------------------------------------------------------------------------- property slot
PROP = {
"roman_ur": {
 "home": ["ghar ke liye", "apne ghar mein", "ghar par", "flat ke liye", "kothi ke liye", "makaan ke liye", "5 marla ke ghar ke liye", "10 marla house par",
          "1 kanal ki kothi ke liye", "home use ke liye", "residential use ke liye", "apne bangalow ke liye", "double story ghar mein", "ghar ki chhat par", "apartment mein"],
 "shop_commercial": ["dukan ke liye", "meri shop par", "office ke liye", "plaza mein", "clinic ke liye", "school ke liye", "restaurant ke liye", "hotel ke liye",
          "showroom ke liye", "petrol pump ke liye", "bank branch ke liye", "marriage hall ke liye", "gym ke liye", "medical store ke liye", "commercial building ke liye", "hospital ke liye", "plaza ki chhat par"],
 "factory_industrial": ["factory mein", "mill ke liye", "godown ke liye", "industrial unit ke liye", "hamari factory ke liye", "textile mill ke liye", "warehouse ke liye",
          "workshop ke liye", "cold storage ke liye", "steel mill ke liye", "flour mill ke liye", "plastic factory ke liye", "industrial estate wali unit ke liye", "foundry ke liye"],
 "farm_agri": ["tubewell ke liye", "zameen par farm ke liye", "agriculture ke liye", "khet mein tubewell ke liye", "poultry farm ke liye", "dairy farm ke liye", "fish farm ke liye",
          "bagh ke liye", "irrigation ke liye", "cattle farm ke liye", "apni zameen ke tubewell par", "agri use ke liye"]},
"en": {
 "home": ["for my house", "for our home", "for my flat", "for a villa", "for my residence", "for our family home", "for a 10 marla house", "for a 1 kanal house", "for my apartment", "on my rooftop at home", "for home use"],
 "shop_commercial": ["for my shop", "for our office", "for a plaza", "for my clinic", "for a school", "for our restaurant", "for a hotel", "for my showroom", "for a petrol pump",
          "for a bank branch", "for a marriage hall", "for our gym", "for my pharmacy", "for a commercial building", "for a hospital", "for our retail store"],
 "factory_industrial": ["for our factory", "for a textile mill", "for a warehouse", "for an industrial unit", "for our workshop", "for a cold storage", "for a steel mill",
          "for our manufacturing plant", "for a flour mill", "for a plastic factory", "for our unit in the industrial estate"],
 "farm_agri": ["for my tubewell", "for our farm", "for agriculture use", "for a poultry farm", "for a dairy farm", "for our orchards", "for irrigation", "for a fish farm", "for our cattle farm", "for farmland pumping"]},
"ur": {
 "home": ["اپنے گھر کے لیے", "گھر میں", "فلیٹ کے لیے", "کوٹھی کے لیے", "مکان کے لیے", "5 مرلہ کے گھر کے لیے", "ایک کنال کی کوٹھی کے لیے", "گھریلو استعمال کے لیے", "اپنے گھر کی چھت پر"],
 "shop_commercial": ["دکان کے لیے", "اپنے آفس کے لیے", "پلازہ کے لیے", "کلینک کے لیے", "اسکول کے لیے", "ریسٹورنٹ کے لیے", "ہوٹل کے لیے", "شوروم کے لیے", "پیٹرول پمپ کے لیے", "میرج ہال کے لیے", "ہسپتال کے لیے", "کمرشل بلڈنگ کے لیے"],
 "factory_industrial": ["فیکٹری کے لیے", "مل کے لیے", "گودام کے لیے", "ورکشاپ کے لیے", "کولڈ اسٹوریج کے لیے", "ٹیکسٹائل مل کے لیے", "انڈسٹریل یونٹ کے لیے", "اپنی فیکٹری میں"],
 "farm_agri": ["ٹیوب ویل کے لیے", "زرعی مقصد کے لیے", "فارم کے لیے", "پولٹری فارم کے لیے", "ڈیری فارم کے لیے", "باغ کے لیے", "آبپاشی کے لیے", "اپنی زمین کے ٹیوب ویل پر"]},
}

# --------------------------------------------------------------------------------------------------- urgency slot
URG = {
"roman_ur": {
 "immediate": ["bohat jaldi chahiye", "urgent hai", "foran lagwana hai", "is hafte install karna hai", "kal visit kar sakte hain?", "do din mein kaam shuru karwana hai",
               "jaldi se jaldi", "aaj hi baat karni hai", "abhi chahiye", "agle hafte tak lagwana hai", "tomorrow visit kar sakte hain?", "asap", "jitni jldi ho sake",
               "is hafte site visit kar dein", "kal subah aa jayein", "turant chahiye", "emergency hai", "kal tak quotation mil jaye to behtar hoga", "aaj shaam tak reply karein",
               "fori tor par rabta karein", "agle 2-3 din mein shuru karna hai", "bas jaldi kar dein", "next week tak kaam shuru hona chahiye", "aaj hi aa kar dekh lein"],
 "soon": ["agle mahine tak lagwana hai", "is mahine ke end tak", "2-3 mahine mein lagwana hai", "next month tak karwana hai", "kuch hafton mein shuru karna hai",
          "garmiyon se pehle lagwana hai", "mahine ke andar kaam ho jaye", "2 mahine mein karna hai", "ek do mahine mein lagwana hai", "agle quarter mein lagwane ka plan hai",
          "mahine ke end tak final karna hai", "agle mahine se shuru karna chahte hain", "tin chaar hafton mein lagwa lein ge", "ab se do mahine ke andar"],
 "exploring": ["abhi sirf options dekh raha hun", "soch raha hun, pehle compare kar raha hun", "sirf maloomat le raha hun", "kuch companies se baat kar rahe hain, dekh rahe hain",
               "abhi plan bana raha hun", "koi jaldi nahi hai", "abhi lagwana nahi, bas pata karna tha", "agle saal tak ka plan hai", "6 mahine baad lagwana hai",
               "future mein lagwane ka soch raha hun", "abhi research kar raha hun", "rates compare kar raha hun", "pehle samajhna chahta hun phir faisla karunga",
               "bas idea lena tha", "filhal sirf jaanna chahta hun", "abhi kuch decide nahi kiya", "jaldi nahi hai, aaram se bata dein", "abhi sirf pooch raha hun"],
},
"en": {
 "immediate": ["It is urgent", "Need it installed as soon as possible", "Want to start this week", "Can you visit tomorrow?", "Need this done immediately", "asap please",
               "we need this right away", "can someone come today?", "urgent requirement", "need it by next week", "Please reply today", "need to begin within a few days",
               "This is time-sensitive, please call back today", "I need the installation done urgently", "Please respond immediately"],
 "soon": ["Planning to install next month", "Looking to proceed within the next two months", "Want it done by the end of this month", "Planning to go ahead in 2-3 months",
          "We'd like to start in about a month", "Hoping to get it done before summer", "within 30 days ideally", "in the next few weeks", "in a couple of months",
          "by the end of next month", "targeting the next quarter", "we want it ready in 6-8 weeks"],
 "exploring": ["Just exploring options for now", "Still comparing a few companies", "No rush, just gathering information", "Only researching at the moment", "not in a hurry",
               "maybe next year", "thinking about it for the future", "haven't decided yet", "just curious at this stage", "planning to install after six months or so",
               "Will decide after comparing quotes", "just want to know my options", "no urgency, take your time", "still in the early research phase"],
},
"ur": {
 "immediate": ["بہت جلدی چاہیے", "فوری لگوانا ہے", "اسی ہفتے انسٹال کرنا ہے", "کل وزٹ ہو سکتا ہے؟", "آج ہی بات کرنی ہے", "ابھی چاہیے", "جلد از جلد", "اگلے ہفتے تک چاہیے",
               "فوراً رابطہ کریں", "ایمرجنسی ہے", "آج ہی جواب دیں", "دو تین دن میں کام شروع کروانا ہے"],
 "soon": ["اگلے مہینے تک لگوانا ہے", "اس مہینے کے آخر تک", "دو تین مہینے میں لگوانا ہے", "گرمیوں سے پہلے لگوانا ہے", "ایک دو مہینے میں", "مہینے کے اندر کام ہو جائے", "چند ہفتوں میں شروع کرنا ہے"],
 "exploring": ["ابھی صرف آپشنز دیکھ رہا ہوں", "سوچ رہا ہوں پہلے موازنہ کر رہا ہوں", "صرف معلومات لے رہا ہوں", "اگلے سال لگوانے کا ارادہ ہے", "ابھی فیصلہ نہیں کیا",
               "کچھ کمپنیوں سے بات کر رہے ہیں", "بس جاننا چاہتا ہوں", "ابھی تحقیق کر رہا ہوں", "چھ مہینے بعد لگوانا ہے"],
},
}

# --------------------------------------------------------------------------------------------------- verbal budget (only ever used WITH a bill that agrees)
BUDG = {
"roman_ur": {"low": ["budget kam hai", "sasta system chahiye", "low budget mein chahiye", "budget tight hai"],
             "medium": ["reasonable price mein chahiye", "medium budget hai", "na bohat mehnga na bohat sasta"],
             "high": ["budget ki koi fikar nahi, best quality chahiye", "premium system chahiye", "paisa koi masla nahi, bas acha kaam chahiye"]},
"en": {"low": ["on a tight budget", "looking for the cheapest reliable option", "low budget"],
       "medium": ["a reasonable mid-range budget", "moderate budget", "something reasonably priced"],
       "high": ["budget is not a concern, want the best quality", "premium system preferred", "money is no issue, want top brands"]},
"ur": {"low": ["بجٹ کم ہے", "سستا سسٹم چاہیے"], "medium": ["مناسب قیمت میں چاہیے", "درمیانہ بجٹ ہے"],
       "high": ["بجٹ کی فکر نہیں، بہترین کوالٹی چاہیے", "پریمیم سسٹم چاہیے"]},
}

# --------------------------------------------------------------------------------------------------- neutral context (no numbers >=500, no urgency wording)
CONTEXT = {
"roman_ur": ["garmiyon mein AC chalane se bill bohat barh jata hai", "load shedding bhi bohat hoti hai hamare area mein", "mere ek dost ne pichle saal lagwaya tha",
             "facebook par aap ka ad dekha tha", "aap ki website dekhi thi", "olx par aap ka number mila", "mere bhai ne aap ka reference diya hai", "youtube par solar ki videos dekhi hain",
             "3 AC aur 2 fridge chalte hain", "chhat par kafi jagah hai aur dhoop poora din aati hai", "pehle UPS lagaya hua hai", "generator ka kharcha bhi bohat hai",
             "ek do companies ke naam suney hain", "do motorain bhi chalti hain", "4 AC garmiyon mein chalte hain", "meter abhi purana wala hai", "pehle se ek chhota UPS hai"],
"en": ["Our AC usage pushes the bill up a lot in summer", "Load shedding is very frequent in our area", "A friend of mine got solar installed last year",
       "I saw your ad on Facebook", "I came across your website", "Got your number from a relative", "I have watched a few videos about solar on YouTube",
       "We run 3 ACs and 2 fridges", "There is plenty of space on the roof and it gets sun all day", "We already have a small UPS", "Generator expenses have also become too much",
       "I have heard of a couple of companies", "We also run a water pump", "Our meter is still the old analog one"],
"ur": ["گرمیوں میں اے سی کی وجہ سے بل بہت بڑھ جاتا ہے", "ہمارے علاقے میں لوڈ شیڈنگ بہت ہوتی ہے", "میرے ایک دوست نے پچھلے سال لگوایا تھا", "فیس بک پر آپ کا اشتہار دیکھا تھا",
       "آپ کی ویب سائٹ دیکھی تھی", "میرے بھائی نے آپ کا حوالہ دیا ہے", "3 اے سی اور 2 فریج چلتے ہیں", "چھت پر کافی جگہ ہے اور دھوپ سارا دن آتی ہے", "پہلے سے یو پی ایس لگا ہوا ہے", "جنریٹر کا خرچہ بھی بہت ہے"],
}

OPEN = {"roman_ur": ["salam", "assalam o alaikum", "aoa", "asalam alaikum", "hello sir", "salam bhai", "bhai", "hello", "salam sir g", "janab", "hi", "salam, mera naam {name} hai", "assalam o alaikum, mein {name} bol raha hun"],
        "en": ["Hello,", "Hi,", "Dear Sir/Madam,", "Good morning,", "Good evening,", "Assalam o Alaikum,", "Hello sir,", "Hi there,", "Dear team,", "Hello, my name is {name}.", "Hi, this is {name}."],
        "ur": ["السلام علیکم", "جناب", "ہیلو", "السلام علیکم جناب", "السلام علیکم، میں {name} بول رہا ہوں", "محترم"]}
CLOSE = {"roman_ur": ["shukriya", "meherbani", "reply karein", "please rabta karein", "jawab ka intezar rahe ga", "call kar lein", "WhatsApp par bata dein", "thanks", "shukria bhai", "allah hafiz"],
         "en": ["Thanks", "Please reply.", "Regards,", "Thank you", "Looking forward to your reply.", "Please call me back.", "Please reply on WhatsApp.", "Best regards,", "thx"],
         "ur": ["شکریہ", "مہربانی", "رابطہ کریں", "جواب کا انتظار رہے گا", "واٹس ایپ پر بتا دیں", "اللہ حافظ"]}

NAMES_M = ["Ali", "Ahmed", "Usman", "Hamza", "Bilal", "Hassan", "Imran", "Kamran", "Faisal", "Zeeshan", "Waqas", "Asif", "Shahid", "Naveed", "Tariq", "Rizwan", "Adeel", "Saad", "Fahad", "Junaid", "Danish", "Noman", "Umair", "Sohail", "Irfan", "Arslan", "Haris", "Talha", "Zubair", "Majid"]
NAMES_F = ["Ayesha", "Fatima", "Sana", "Hina", "Maryam", "Nida", "Amna", "Sadia", "Rabia", "Saima", "Iqra", "Bushra", "Farah", "Mehwish", "Zainab"]
SURN = ["Khan", "Malik", "Butt", "Sheikh", "Chaudhry", "Raza", "Qureshi", "Siddiqui", "Mirza", "Ansari", "Baig", "Shah", "Awan", "Iqbal", "Hussain", "Ghani", "Rana", "Bhatti", "Cheema", "Javed"]

# property attachments for SUPPORT messages (a complaint cannot say "for my factory")
SUP_PROP = {
"roman_ur": {"home": ["ghar wala system hai", "ghar mein lagaya hua system", "ye ghar ka system hai"], "shop_commercial": ["dukan wala system hai", "office mein lagaya hua system", "clinic wala system hai", "plaza wala system hai"],
             "factory_industrial": ["factory wala system hai", "mill ka system hai", "godown mein lagaya hua system"], "farm_agri": ["tubewell wala system hai", "farm ka system hai", "zameen par lagaya hua system"]},
"en": {"home": ["it is the system at my house", "this is the home system", "the system installed at our home"], "shop_commercial": ["it is installed at my shop", "this is the system at our office", "the system at our clinic"],
       "factory_industrial": ["it is installed at our factory", "this is the system at our mill", "the plant at our warehouse"], "farm_agri": ["the system runs our tubewell", "it is at our farm", "the system on our poultry farm"]},
"ur": {"home": ["یہ گھر کا سسٹم ہے", "گھر میں لگا ہوا سسٹم"], "shop_commercial": ["یہ دکان کا سسٹم ہے", "آفس میں لگا ہوا سسٹم", "کلینک کا سسٹم ہے"],
       "factory_industrial": ["یہ فیکٹری کا سسٹم ہے", "مل میں لگا ہوا سسٹم"], "farm_agri": ["یہ ٹیوب ویل کا سسٹم ہے", "فارم میں لگا ہوا سسٹم"]},
}
