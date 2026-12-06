# App ko kya chahiye, aur aage kya improve ho sakta hai (2026-12-05)

`.env` file: `D:\python\intern\leadpilot\.env`. Keys kabhi chat mein paste na karein aur git mein commit na karein.
Har badlav ke baad app band karke dobara chalayein.

## Aap se kya chahiye

### 1. Chatbot ki key (free plan)
1. https://console.groq.com par apna account banayein.
2. https://console.groq.com/keys par "Create API Key".
3. `.env` mein nayi line: `CHAT_API_KEY=yahan_key`
4. Test (lagbhag 9 minute): `.\.venv\Scripts\python.exe -m tests.chat_eval --live`
5. Mujhe sirf aakhri score aur MISS wali lines bhejein.

Model pehle se `openai/gpt-oss-20b` set hai. Free plan ki sahi limits apne console ke Limits page par dekhein.

### 2. Secrets (agar `.env` mein nahi hain)
`FLASK_SECRET_KEY`, `LP_HMAC_SECRET`, `LP_INTERNAL_TOKEN`: har aik ke liye alag value:
`.\.venv\Scripts\python.exe -c "import secrets;print(secrets.token_urlsafe(32))"`

### 3. Team ka data (app ke andar, admin login se)
- Team page: har installer ka account aur **city**. City ke baghair order pool mein jata hai.
- Settings page: owner email, backup email, kitne minute mein call na ho to alert.
- Purane "Hacker" naam wale accounts: disable karein ya batayein ke delete karne hain.

### 4. Asli email (sirf n8n ke liye)
Test ke liye Mailpit (local, email bahar nahi jati). Asli email ke liye SMTP account (host, port, user, app password), jo aap khud n8n ke Credentials mein daalenge. Steps: `n8n/README.md`.

### 5. Company ki cheezein
Naam, logo, phone, kin cities mein kaam, asli system sizes aur prices. Abhi bill se kW ka andaza andaaza hi hai (code mein fixed ranges).

### 6. Asli customer messages (sab se bara quality faida)
Score nikalne wala model banawati (synthetic) messages par trained hai. 300+ asli messages, naam aur phone hata kar aur sahi label ke saath, accuracy ko asli banayenge.

### 7. Internet par chalane ke liye
Abhi app sirf aap ke computer par hai. Customers ke liye server, domain, HTTPS aur `APP_ENV=prod` chahiye. Free hosting ki shartein badalti rehti hain; chunne se pehle dobara check karna hoga.

## Jo abhi baqi hai
| Kaam | Halat | Faida |
| --- | --- | --- |
| Chatbot asli model par | key ka intezar | zaroori |
| n8n workflows asli n8n par | install/test jari | automation |
| Andar ke pages (dashboard, leads, lead detail) ka design | animation add hui, layout wahi hai | UI |
| Chatbot se follow-up baat ("us ka phone?") | sirf AI mode mein, test nahi | chat |
| Customer ko status badalne par message | nahi bana | customer experience |
| Quote ka PDF, site visit calendar | nahi bana | installer ka kaam |
| Password reset email se | nahi; admin reset karta hai | suvidha |
| Reports (city / installer wise conversion) | basic counts | admin |
| Urdu interface | nahi, sirf input Urdu | customer |
| Load test, deployment, off-computer backup | nahi hua | production |
| FYP SRS/SDD | code freeze ke baad | university |
