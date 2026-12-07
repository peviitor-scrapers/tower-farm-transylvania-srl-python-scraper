# Instrucțiuni pentru mentenanță asistată

Scopul este exclusiv TOWER FARM TRANSYLVANIA SRL, CUI 37723473, cu ofertele publice ANOFM. Citește README și capitolele 11, 13 și 16 din scraper-doc înainte de schimbări.

Verifică identitatea și sursa înainte de a modifica configurația. Nu colecta descrieri, contacte, CV-uri, candidați sau aplicații și nu salva răspunsurile brute. Folosește sentinele fictive în teste.

Rulează testele offline, apoi un dry-run. Verifică fișierele generate. Un dry-run poate face POST de căutare către ANOFM, dar nu trebuie să modifice peviitor. Nu considera răspunsul de upload suficient: confirmă indexarea. Păstrează starea și auditul între rulări.

Nu modifica automat datele altui scraper. Nu schimba limita de vechime sau politica de deduplicare fără a explica efectul. Backendul poate ignora expirationdate; verifică implementarea actuală a API-ului înainte de a schimba tratarea acestei limitări.
