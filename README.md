# Kostki Server

Katalog gier LAN i HTTPS, panel administracyjny oraz instalator dla Proxmox VE. Panel pokazuje aktywne światy, liczbę graczy, stan usług i dzienniki. Pozwala zarządzać katalogiem, jednym lokalnym światem oraz podpisanymi aktualizacjami.

**Repozytorium zawiera wyłącznie kod serwera.** Katalog i panel działają samodzielnie. Prowadzenie rozgrywki na tym samym serwerze wymaga własnego eksportu gry dla Linux x86_64. Instalator i aktualizacje nie pakują plików gry.

## Instalacja na Proxmox VE

Wklej tę jedną komendę do konsoli **hosta Proxmox VE** jako root. Potrzebujesz narzędzi curl i ssh-keygen, dostępu do GitHuba oraz repozytoriów Debiana. Do instalacji wystarczy sieć lokalna i dostęp do internetu. Domenę oraz adres Nginxa możesz podać później.

```bash
(set -e; f=$(mktemp); trap 'rm -f -- "$f"' EXIT; curl -qfsSL --proto '=https' --proto-redir '=https' https://github.com/Kozik248/Kostki-Server/releases/download/v1.1.0/install.sh -o "$f"; echo "a419ba0e86c6cfef0fa89ce14ed25c51fad418cded583f05c0d6e1a247ed1d2a  $f" | sha256sum -c -; bash "$f")
```

Polecenie sprawdza sumę SHA-256 skryptu dla wersji 1.1.0. Skrypt weryfikuje podpis Ed25519 instalatora i integralność paczki. Po zatwierdzeniu ustawień kreator tworzy nieuprzywilejowany kontener Debian 13 amd64. Domyślne zasoby to 4 vCPU, 8 GiB RAM i 20 GiB dysku. Zapisz hasło wyświetlone na końcu.

**Pierwsze logowanie** — otwórz `http://IP_KONTENERA:8080` z innego urządzenia w zaufanej sieci. Połączenie HTTP nie jest szyfrowane. Nie przekierowuj portu 8080 w routerze. W zakładce **Sieć** możesz włączyć dostęp przez własną domenę HTTPS i podać prywatny IPv4 Nginxa. Lokalny adres pozostaje dostępny. Instalator nie konfiguruje Nginxa ani tunelu.

**Aktualizacja z 1.0.0** — w dotychczasowym panelu wybierz Aktualizacje → Sprawdź i zainstaluj. Dotychczasowa domena i adres Nginxa zostają zachowane. Dostęp lokalny wymaga dopuszczenia zaufanych urządzeń do portu 8080 na zaporze.

Odcisk klucza wydawcy to `SHA256:JbNV3NnS+1ooMg2Nytlbrmq96td69TCorGLf8hmGUzg`. Klucz publiczny do sprawdzania aktualizacji trafia do kontenera automatycznie. Codzienne aktualizacje włączysz w panelu.

[Pełna instrukcja i instalacja lokalna](proxmox/README.md) · [Konfiguracja Nginxa](proxmox/nginx.example.conf)

| Usługa | Adres lub port | Dostęp |
| --- | --- | --- |
| Panel | HTTP w LAN i opcjonalnie HTTPS na własnej domenie | Logowanie administratora |
| Lista publiczna | `/v1/games` | Przez istniejący Cloudflare Tunnel i Nginx |
| Panel i API w kontenerze | TCP 8080 | Zaufane urządzenia w LAN i skonfigurowany Nginx |
| Katalog LAN | TCP 8787 | Tylko z zaufanej sieci |
| Opcjonalny świat | UDP 42069 | Bezpośrednie połączenie graczy |

## Sam katalog LAN

Do lokalnej próby wystarczy Python i standardowa biblioteka. Na Windows możesz też uruchomić `Start-Katalog.cmd`.

```bash
python3 master.py
```

Otwórz [lokalną listę gier](http://127.0.0.1:8787/v1/games). Aby udostępnić listę w zaufanej sieci, podaj własny adres IPv4 przez `--bind`. Nie wystawiaj serwera LAN w internecie. Zgłoszenia wygasają po 45 sekundach bez odświeżenia.

## Testy

Na Linux z Pythonem 3.11+, Flask, Waitress i OpenSSH uruchom z katalogu repozytorium

```bash
python3 -B -m unittest discover -s . -v
PYTHONPATH=.:proxmox python3 -B -m unittest discover -s proxmox -v
```

Test podpisu tworzy tymczasową parę kluczy i sprawdza także odrzucenie zmienionego manifestu.
