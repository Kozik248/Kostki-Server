# Kostki Server

Katalog gier LAN i HTTPS, panel administracyjny oraz instalator dla Proxmox VE. Panel pokazuje aktywne światy, liczbę graczy, stan usług i dzienniki. Pozwala zarządzać katalogiem, jednym lokalnym światem oraz podpisanymi aktualizacjami.

**Repozytorium zawiera wyłącznie kod serwera.** Katalog i panel działają samodzielnie. Prowadzenie rozgrywki na tym samym serwerze wymaga własnego eksportu gry dla Linux x86_64. Instalator i aktualizacje nie pakują plików gry.

## Szybki start na Proxmox VE

W katalogu repozytorium uruchom polecenie z Pythonem 3.11 lub nowszym.

```bash
python3 -B proxmox/build.py
```

Przenieś `dist/kostki-install.run` i `dist/kostki-install.sha256` na host Proxmox. Sprawdź [instrukcję instalacji](proxmox/README.md) i [konfigurację Nginxa](proxmox/nginx.example.conf). W katalogu z przesłanymi plikami jako root uruchom

```bash
sha256sum -c kostki-install.sha256 && bash kostki-install.run --check
bash kostki-install.run
```

Kreator tworzy nieuprzywilejowany kontener Debian 13. Ustawienia domyślne to 4 vCPU, 8 GiB pamięci i 20 GiB dysku. Możesz je zmienić podczas instalacji.

| Usługa | Adres lub port | Dostęp |
| --- | --- | --- |
| Panel | HTTPS na własnej domenie | Logowanie administratora |
| Lista publiczna | `/v1/games` | Przez istniejący Cloudflare Tunnel i Nginx |
| Panel i API w kontenerze | TCP 8080 | Tylko z zaufanego Nginxa |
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
