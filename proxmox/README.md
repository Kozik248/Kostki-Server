# Kostki na Proxmox VE

Kreator tworzy jeden nieuprzywilejowany kontener Debian 13 amd64. W środku działają katalog gier i panel oraz opcjonalnie jeden dedykowany świat. Pozostałe serwery mogą zgłaszać się do katalogu z innych komputerów. Ich ustawienia i zapisy są u ich gospodarzy.

**Dostęp lokalny** — z komputera w zaufanej sieci wejdź na `http://IP_KONTENERA:8080`. Adres oraz hasło wyświetlą się po instalacji. Domena i serwer pośredniczący są opcjonalne.

**Opcjonalna trasa zewnętrzna**
Internet → Cloudflare Tunnel → Twój Nginx → prywatny adres kontenera na TCP 8080

Instalator nie zmienia konfiguracji Cloudflare, Nginxa ani routera. Nie potrzebuje tokenu tunelu. Udostępnij osobną nazwę hosta obsługiwaną już przez tunel, bez prefiksu ścieżki. Nginx musi mieć dostęp do kontenera przez zaufaną sieć. Ostatni odcinek używa HTTP.

## 1. Przygotuj adresy

| Co | Przykład | Gdzie użyć |
|---|---|---|
| Domena HTTPS | `gry.example.org` | Zakładka Sieć, Nginx, klient gry |
| Źródło połączeń z cloudflared widziane przez Nginx | `192.168.1.10` | Dyrektywa `allow` w Nginxie |
| Adres Nginxa widziany przez kontener | `192.168.1.20` | Zakładka Sieć |
| Nowy kontener | `192.168.1.50/24` | Kreator i adres docelowy w Nginxie |
| Brama | `192.168.1.1` | Przy ręcznym ustawieniu IPv4 |

Podstaw własne wartości. Jeśli używasz Docker lub NAT, sprawdź źródło połączenia po translacji. Nie ufaj wspólnemu adresowi bramy, przez który może łączyć się dowolne urządzenie. Wybierz stały adres kontenera albo zarezerwuj adres DHCP. Potrzebujesz dostępu do repozytoriów Debiana oraz szablonów Proxmoxa.

## 2. Uruchom instalator

Jako root w konsoli hosta Proxmox VE wykonaj

```bash
bash -c "$(curl -fsSL https://github.com/Kozik248/Kostki-Server/releases/latest/download/install.sh)"
```

GitHub wybiera najnowsze stabilne wydanie. Pobrany skrypt weryfikuje podpis instalatora z tego samego wydania, więc publikacja nowej wersji w trakcie pobierania nie miesza paczek. [Wariant bez instalacji i wersja z dodatkową kontrolą sumy skryptu](../README.md#instalacja-na-proxmox-ve) są w głównej instrukcji. Po sprawdzeniu podpisu przejdź do pytań kreatora poniżej.

### Alternatywa dla własnego wydania lokalnego

Zbuduj instalator z katalogu głównego repozytorium poleceniem `python -B proxmox/build.py` (Python 3.11+). Pliki znajdziesz w `dist/`. Katalog i panel działają bez eksportu gry.

W PowerShell w katalogu projektu podmień `IP_PROXMOXA` i wykonaj

```powershell
scp .\dist\kostki-install.run .\dist\kostki-install.sha256 root@IP_PROXMOXA:/root/
```

W konsoli **hosta Proxmox VE** jako root wykonaj

```bash
cd /root
sha256sum -c kostki-install.sha256 && bash ./kostki-install.run --check && bash ./kostki-install.run
```

Porównaj sumę z zaufaną lokalną kopią. Opcja `--check` sprawdza zawartość bez tworzenia kontenera. Lokalna paczka startowa zawiera narzędzia serwera bez gry. Suma pomaga wykryć uszkodzenia podczas kopiowania. Nie poświadcza tożsamości wydawcy.

### Kreator instalacji

Układ menu i komunikatów pochodzi z [Community Scripts](https://github.com/community-scripts/core/tree/main/ui). Kostki Server to niezależny instalator. Nie pobiera kodu Community Scripts podczas instalacji.

Używaj strzałek, Tab i Enter. **Next** przechodzi dalej, **Back** cofa, a Esc i **Exit Script** przerywają instalację. Okna wymagają programu `whiptail` i terminala o rozmiarze co najmniej 64 × 22. W trybie tekstowym użyj `b` lub `q`.

- **Default Install** dobiera wolny numer CT i aktywne magazyny. Preferuje `local-lvm` na dysk i `local` na szablony. Ustawia 4 vCPU, 8192 MiB RAM, 20 GiB dysku, 512 MiB swap i DHCP na `vmbr0`. Zarezerwuj adres w DHCP.
- **Advanced Install** pozwala zmienić numer CT, dysk, CPU, RAM, magazyny i most. Możesz wybrać DHCP lub prywatny adres IPv4 z maską i bramą.
- **User Defaults** wczytuje własne zasoby i most, dobiera wolny numer i magazyny oraz korzysta z DHCP.
- **Settings** pozwala zapisać ustawienia Kostek do `~/.kostki-server.defaults` na hoście lub włączyć **Verbose Mode** na czas bieżącej instalacji.

Sprawdź podsumowanie i wybierz **Create LXC** (w trybie tekstowym `y`). Dopiero wtedy zacznie się przygotowanie szablonu. Żółty wskaźnik oznacza pracę w toku, zielone znaki potwierdzają ukończenie etapów. W razie przerwania instalacji utworzony kontener pozostaje na hoście.

**Zapisz wygenerowane hasło administratora** i adres panelu z końca instalacji. Katalog i panel uruchamiają się od razu. Świat początkowo jest zatrzymany.

Jeżeli masz już osobny, czysty Debian 13 amd64 z systemd, możesz uruchomić tam ten sam plik. Po potwierdzeniu zainstaluje usługi bez tworzenia kolejnego CT. Nie uruchamiaj samodzielnie źródłowego `install.sh` bez paczki.

## 3. Zaloguj się lokalnie i opcjonalnie włącz domenę

1. W zaufanej sieci otwórz np. `http://192.168.1.50:8080`. Użyj adresu z podsumowania i hasła administratora. Lokalny HTTP nie szyfruje danych. Ogranicz dostęp zaporą do zaufanych komputerów i Nginxa. Z sieci publicznej używaj wyłącznie HTTPS.
2. Jeśli korzystasz wyłącznie z LAN, możesz przejść do kroku 4. Aby skonfigurować dostęp zewnętrzny, otwórz **Sieć**, zaznacz **Włącz dostęp przez domenę HTTPS** i wpisz samą domenę oraz prywatny adres IPv4 Nginxa. Kliknij **Zapisz ustawienia sieci**.
3. Panel stosuje zmiany od razu. Przy zmianie domeny lub proxy z sesji HTTPS zaloguj się ponownie pod nowym adresem lub lokalnie. Odznaczenie opcji i zapis wyłącza dostęp przez domenę i przełącza ustawienia publikacji świata na LAN. Jeżeli świat już działa, uruchom go ponownie, żeby zmienił katalog.
4. W instalacjach sprzed 1.2.0 najpierw [odśwież aktualizator](../README.md#aktualizacja-w-konsoli-kontenera). Ustawienia poprzedniej wersji pozostają aktywne do pierwszego zapisu w zakładce Sieć.

### Własny Nginx

Skorzystaj z [nginx.example.conf](nginx.example.conf). Zachowaj kopię aktualnej konfiguracji. Przykład zakłada, że tunel dochodzi do Nginxa po HTTP na porcie 80. Zachowaj własny port i sposób odbioru ruchu. Podmień domenę, źródło tunelu i wszystkie trzy adresy `proxy_pass`. Strefy limitów wstaw w kontekście `http`. Jeśli masz już blok `server` tej domeny, połącz reguły w jednym bloku. Sprawdź konfigurację przed przeładowaniem.

```bash
nginx -t && systemctl reload nginx
```

Nginx musi dostawać prawidłowy Host, `X-Forwarded-Proto: https` i `CF-Connecting-IP` z zaufanego tunelu. Ogranicz tę trasę do źródła cloudflared. Gdy używasz modułu realip, filtruj źródło przed podmianą adresu, np. zaporą na dedykowanym porcie. Jeśli procesy działają na tym samym serwerze, sprawdź czy źródłem jest `127.0.0.1`. Zablokuj bezpośredni dostęp z internetu. Nginx ma **nadpisać** nagłówek `X-Kostki-IP` wartością `$http_cf_connecting_ip`. Aplikacja sprawdza adres Nginxa i nazwę domeny. [Nagłówki Cloudflare](https://developers.cloudflare.com/fundamentals/reference/http-headers/) · [proxy_set_header w Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header)

- TCP 8080 dopuść wyłącznie z zaufanej sieci administracyjnej i Nginxa. Nie wystawiaj portu bezpośrednio do internetu. Adres LAN wymaga prywatnego źródła IPv4 i zgodnego nagłówka Host z portem 8080.
- TCP 8787 jest dla zaufanej sieci LAN. TCP 8788 słucha tylko na pętli lokalnej CT. Żadnego z tych portów nie przekierowuj w routerze.
- Wyłącz cache dla domeny. Ścieżki gry `/v1/games` i `/v1/games/withdraw` mają działać bez strony logowania Cloudflare Access i bez wyzwań przeglądarkowych. Resztę domeny można dodatkowo chronić przez Access. Panel wymaga własnego hasła. Sesja wygasa po 30 minutach.
- Wpisz w przeglądarce `https://gry.example.org/`. Powinien pojawić się ekran logowania. Sprawdź `https://gry.example.org/v1/games`. Oczekiwany wynik na początku to `{"games":[]}`. Zapytanie o `/status` bez logowania powinno zwrócić 401.

## 4. Uruchom i sprawdź grę

Ten krok jest opcjonalny. Do uruchomienia świata potrzebujesz własnego, zgodnego eksportu gry Linux x86_64. Poza repozytorium prześlij oba pliki na hosta do `/root/`. Podstaw numer CT zamiast 123 i wykonaj na hoście

```bash
pct push 123 /root/Kostki.x86_64 /opt/kostki/game/Kostki.x86_64 --perms 0755
pct push 123 /root/Kostki.pck /opt/kostki/game/Kostki.pck --perms 0644
```

**Najpierw LAN.** Otwórz Ustawienia świata, wpisz nazwę i pozostaw publikację HTTPS wyłączoną. Kliknij Zapisz ustawienia, potem w Usługach i grach uruchom Serwer świata. W kliencie z tymi zmianami wybierz Gra sieciowa → Gry publiczne i wpisz `192.168.1.50:8787`. Kliknij Odśwież. Dołącz do świata i sprawdź liczbę graczy po około 15 sekundach.

**Publiczna lista.** Włącz Publikuj przez HTTPS, zapisz i zrestartuj świat. W grze wpisz `https://gry.example.org` jako adres katalogu. Zewnętrzni gospodarze mogą ustawić tę samą domenę w grze, wrócić do hostowania i zaznaczyć pokazywanie gry w katalogu. Adres wykrywany jest z połączenia HTTPS gospodarza, port pochodzi z ustawień gry. Wpis jest odnawiany co 15 sekund i wygasa po 45 sekundach. Katalog udostępnia publicznie nazwę gry, IPv4, port i liczbę graczy. Publiczny wpis nie potwierdza dostępności portu ani tożsamości gospodarza.

**Rozgrywka korzysta z osobnego połączenia ENet po UDP.** Zwykła trasa HTTPS Cloudflare Tunnel obsługuje panel i katalog. Przy grze spoza LAN potrzebujesz osiągalnego publicznego IPv4 i przekierowania wybranego portu UDP, domyślnie 42069, na ten sam port CT. Testuj z innej sieci. Przy CGNAT, VPN, wyjściu po IPv6 albo innym adresie wyjściowym niż przychodzący samo zgłoszenie gry może nie wystarczyć. Zgłoszenie przez IPv6 jest odrzucane. Nie używaj trybu Pseudo IPv4 z nadpisywaniem nagłówków. [Protokoły publikowanych aplikacji Cloudflare](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/routing-to-tunnel/protocols/)

Obecna gra nie uwierzytelnia graczy. Do pierwszych prób użyj zaufanej grupy i ogranicz dostęp UDP zaporą. Panel nie zabezpiecza protokołu rozgrywki. Domyślny autozapis co pięć minut działa, gdy są gracze. Stop i restart rozłączają graczy i mogą utracić zmiany od ostatniego zapisu. Świat przy starcie ładuje `auto_slot_1.save`, jeśli istnieje. Regularnie wykonuj kopie CT, szczególnie przed aktualizacjami.

## 5. Obsługa i diagnostyka

Na hoście wybierz `pct enter 123`, podstawiając numer CT. W kontenerze możesz użyć

```bash
kostki-admin password
systemctl status kostki-panel kostki-master kostki-world
journalctl -u kostki-panel -u kostki-master -u kostki-world -n 100 --no-pager
systemctl list-timers kostki-update.timer
```

Pierwsze polecenie zmienia hasło i unieważnia sesje. Dane gry są w `/var/lib/kostki-world/data/godot/app_userdata/Kostki`, ustawienia świata w `/var/lib/kostki-panel/world.json`, adres lokalny w `/etc/kostki/ip`, a ustawienia domeny i Nginxa po pierwszym zapisie w `/var/lib/kostki-panel/network.json`. Kreator zachowuje CT po błędzie, aby można było odczytać dzienniki. Nie nadpisuje istniejących usług.

| Objaw | Co sprawdzić |
|---|---|
| 403 przez HTTPS | Źródło tunelu i Nginxa, Host, zgodność domeny, obecność nagłówków |
| 502 / 504 | Trasa Nginx → CT, port 8080, zapora i stan kostki-panel |
| 422 przy publikacji | Prawdziwy publiczny IPv4 w CF-Connecting-IP, nadpisanie X-Kostki-IP, port od 1024 |
| 409 po restarcie | Poprzedni wpis wygasa po 45 sekundach |
| Lista działa, dołączenie zawodzi | UDP, NAT, zapora, zgodność wersji, test z innej sieci |

### Aktualizacja w konsoli kontenera

[Instrukcja uruchomienia `update` i dodania polecenia w starszym kontenerze](../README.md#aktualizacja-w-konsoli-kontenera) dotyczy instalacji z podpisanych wydań. Na hoście Proxmox najpierw wejdź do właściwego kontenera.

Polecenie uruchamia `kostki-update.service` i czeka na zakończenie tej samej usługi, z której korzystają panel i harmonogram. W trybie szczegółowym na końcu pokazuje jej dziennik. Błąd usługi zwraca kod 1. Aktualizacja nie zmienia harmonogramu ani pakietów Debiana.

Od 1.4.0 aktualizator zapisuje postęp etapów w `/var/lib/kostki-updates/progress.json`. Panel sprawdza też stan usługi systemd, aby rozpoznać przerwaną instalację i odróżnić kolejne uruchomienia. Pasek widać we wszystkich zakładkach. Po restarcie panel sam ponawia połączenie i odświeża stronę po zakończeniu pracy aktualizatora. Plik `/var/lib/kostki-panel/session.key` należy chronić jak hasło. Zmiana hasła lub wygaśnięcie sesji wymaga ponownego logowania.

### Zapis świata przed aktualizacją

Panel i katalog działają samodzielnie. Pomiń ten krok, jeśli kontener nie prowadzi rozgrywki. Zapis na żądanie wymaga zgodnego eksportu gry dla Linuksa oraz aktualizatora w wersji co najmniej 1.2.0.

W istniejącym kontenerze zaplanuj jednorazową przerwę. Zabezpiecz dane i zatrzymaj świat po zapisie. Wgraj nowy eksport jak w punkcie 4. Po sprawdzeniu podpisu **instalatora z tą zmianą** uruchom w kontenerze jako root `bash ./kostki-install.run --enable-update`. Opcja odświeża narzędzie konsolowe i aktualizator, korzystając z dotychczasowego klucza wydawcy. Następnie uruchom świat. Nie używaj w tym celu instalatora 1.1.3.

Po pobraniu i weryfikacji nowszej wersji aktualizator prosi aktywną grę o zapis `auto_slot_1`, także bez graczy. Bez potwierdzenia świeżego zapisu od bieżącego procesu przerywa operację. Gracze zostają rozłączeni podczas zatrzymywania usługi. Po aktualizacji serwer wczytuje zapis i potwierdza gotowość. Gracze muszą dołączyć ponownie. Wyłączony świat pozostaje wyłączony. Jeśli test usług lub wczytanie świata nie powiedzie się, aktualizator próbuje przywrócić poprzednią wersję i uruchomić świat z zapisu. Sprawdź dziennik przez `journalctl -u kostki-update -u kostki-world -n 100 --no-pager`.

## 6. Podpisane wydania z GitHub Releases

Przed budową wydania wpisz jego numer i listę zmian po polsku w `proxmox/changes.json`. Numer musi odpowiadać `proxmox/VERSION` i wersji w `install.sh`. Lista trafia do podpisanego manifestu `kostki.json`. Panel odczytuje ją bez pobierania archiwów i bez uruchamiania usługi aktualizacji.

Podpisany instalator z GitHub Releases zawiera klucz publiczny. Wystarczy włączyć aktualizacje w panelu. Poniższe kroki 1–2 dotyczą własnego klucza i lokalnej instalacji bez podpisu. Mechanizm pobiera cztery **publicznie dostępne** pliki z najnowszego stabilnego wydania `Kozik248/Kostki-Server`. Nie publikuje niczego samodzielnie. Archiwum aktualizacji obejmuje wyłącznie kod serwera.

1. Na komputerze wydawcy w PowerShell utwórz oddzielny klucz, zabezpiecz go hasłem i zachowaj kopię poza projektem. Użyj nowej nazwy pliku, jeśli taki klucz już istnieje.

```powershell
ssh-keygen -t ed25519 -f "$HOME\.ssh\kostki-release"
ssh-keygen -lf "$HOME\.ssh\kostki-release.pub"
scp "$HOME\.ssh\kostki-release.pub" root@IP_PROXMOXA:/root/
```

2. Na hoście Proxmox podmień 123 na numer CT. Porównaj odcisk klucza z wynikiem z komputera wydawcy. Do CT przenieś wyłącznie plik publiczny.

```bash
ssh-keygen -lf /root/kostki-release.pub
pct push 123 /root/kostki-release.pub /root/kostki-release.pub
pct exec 123 -- kostki-admin trust /root/kostki-release.pub
```

3. Do następnego wydania zwiększ numer w `proxmox/VERSION` i w głównym `install.sh`, np. do `1.1.1`. Sprawdź, czy klucz w skrypcie odpowiada kluczowi wydawcy. Zachowaj nazwę pliku `install.sh` w każdym wydaniu. Krótka komenda w README jest stała. Adres i sumę SHA-256 zmieniaj tylko wtedy, gdy chcesz odświeżyć przykład przypisany do konkretnej wersji. Użyj Python 3.11+ i OpenSSH z obsługą podpisów.

```powershell
python -B proxmox/build.py --sign-key "$HOME\.ssh\kostki-release"
```

4. Sprawdź, czy w `dist` powstał `install.sh`. Brak pliku oznacza niezgodność klucza lub wersji. W GitHub Releases opublikuj razem `install.sh`, `kostki-install.run`, `kostki-install.run.sig`, `kostki-install.sha256`, `publisher.pub`, `kostki.json`, `kostki.json.sig` oraz `kostki-server.tar.gz` i `kostki-tools.tar.gz` z `dist` pod tagiem `v<wersja>`. Ustaw wydanie jako najnowsze stabilne. Plik instalatora służy do nowych instalacji. Zbudowany z opcją podpisu zawiera już publiczny klucz aktualizacji. Nie przekazuj nikomu klucza prywatnego.
5. W panelu wybierz Aktualizacje → Zainstaluj albo włącz codzienne sprawdzanie. Timer działa między 04:00 a 04:15 czasu kontenera i może nadrobić pominięty termin. Aktualizator sprawdza podpis manifestu, wersję, sumę SHA-256 i zestaw plików. Wymaga 128 MiB wolnego miejsca. Przełącza wersję i próbuje przywrócić poprzednią po nieudanym teście usług. Przy przejściu z wersji starszej niż 1.4.0 zaloguj się ponownie. Pasek pojawi się przy następnej instalacji.

Podpisany manifest obejmuje dwie paczki. Pierwsza zawiera panel, katalog i program uruchamiający świat. Druga zawiera aktualizator, polecenia administratora i definicje usług systemd. Aktualizator sprawdza obie paczki przed zmianą wersji i przywraca poprzednie pliki po nieudanym teście. Eksport gry, dane, hasła, Nginx i tunel pozostają poza aktualizacją. [Podpisy OpenSSH](https://man.openbsd.org/ssh-keygen.1) · [Adresy wydań GitHub](https://docs.github.com/en/repositories/releasing-projects-on-github/linking-to-releases)
