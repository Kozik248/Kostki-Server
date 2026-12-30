# Kostki Server

Katalog gier LAN i HTTPS, panel administracyjny oraz instalator dla Proxmox VE. Panel pokazuje aktywne światy, liczbę graczy, stan usług i dzienniki. Pozwala zarządzać katalogiem, jednym lokalnym światem oraz podpisanymi aktualizacjami.

**Repozytorium zawiera wyłącznie kod serwera.** Katalog i panel działają samodzielnie. Prowadzenie rozgrywki na tym samym serwerze wymaga własnego eksportu gry dla Linux x86_64. Instalator i aktualizacje nie pakują plików gry.

## Instalacja na Proxmox VE

Wklej w konsoli **hosta Proxmox VE** jako root. Ta sama komenda pobiera [najnowsze stabilne wydanie](https://github.com/Kozik248/Kostki-Server/releases/latest).

```bash
bash -c "$(curl -fsSL https://github.com/Kozik248/Kostki-Server/releases/latest/download/install.sh)"
```

Skrypt startowy pobierasz przez HTTPS z GitHub Releases. Skrypt sprawdza podpis Ed25519 instalatora i integralność paczki. Potrzebujesz curl, ssh-keygen oraz dostępu do GitHuba i repozytoriów Debiana.

Wybierz **Default Install** lub **Advanced Install**. W **Settings** możesz zapisać własne ustawienia dla opcji **User Defaults**. Strzałki zmieniają wybór, Tab przełącza przyciski, a Enter zatwierdza. Po wybraniu **Create LXC** kreator tworzy nieuprzywilejowany kontener Debian 13 amd64. Domyślne zasoby to 4 vCPU, 8 GiB RAM i 20 GiB dysku. Zapisz hasło wyświetlone na końcu.

<details>
<summary>Sprawdzenie najnowszego wydania bez tworzenia kontenera</summary>

```bash
bash -c "$(curl -fsSL https://github.com/Kozik248/Kostki-Server/releases/latest/download/install.sh)" -- --check
```

</details>

<details>
<summary>Instalacja konkretnej wersji 1.4.0 z dodatkową kontrolą SHA-256 skryptu startowego</summary>

Krótka komenda ufa skryptowi startowemu pobranemu z GitHuba. Poniższa komenda przed uruchomieniem sprawdza także jego sumę, przypisaną do wersji 1.4.0. Nie wybiera kolejnych wydań.

```bash
(set -e; f=$(mktemp); trap 'rm -f -- "$f"' EXIT; curl -qfsSL --proto '=https' --proto-redir '=https' https://github.com/Kozik248/Kostki-Server/releases/download/v1.4.0/install.sh -o "$f"; echo "b28b27ea65da36f8152da26d9ce5ab284ff58e6196a0495338b5ce2959151b56  $f" | sha256sum -c -; bash "$f")
```

</details>

**Pierwsze logowanie** — otwórz `http://IP_KONTENERA:8080` z innego urządzenia w zaufanej sieci. Połączenie HTTP nie jest szyfrowane. Nie przekierowuj portu 8080 w routerze. W zakładce **Sieć** możesz włączyć dostęp przez własną domenę HTTPS i podać prywatny IPv4 Nginxa. Lokalny adres pozostaje dostępny. Instalator nie konfiguruje Nginxa ani tunelu.

## Sprawdzanie wersji w panelu

Po zalogowaniu kliknij status obok numeru wersji w przeglądzie serwera. W zakładce **Aktualizacje** zobaczysz najnowszą stabilną wersję, listę zmian i czas sprawdzenia. Przycisk **Sprawdź teraz** pobiera informacje o wydaniu bez instalacji. Wybierz **Zainstaluj** i potwierdź, aby rozpocząć aktualizację.

Otwarty panel odświeża informacje co 15 minut. Ręczne odczyty w ciągu 30 sekund korzystają z wyniku ostatniej próby. Panel sprawdza podpis wydawcy przed pokazaniem zmian. Dane o dostępności są niezależne od ostatniej próby instalacji i harmonogramu.

Od wersji 1.4.0 panel pokazuje postęp instalacji i nazwę bieżącego etapu. Procent oznacza etap całej operacji, nie liczbę pobranych bajtów. Przy restarcie połączenie może się na chwilę przerwać. Po zakończeniu panel odświeży się i wróci do otwartej zakładki, o ile sesja jest ważna. Po błędzie sprawdź **Dziennik → Aktualizacje**.

Przy przejściu ze starszej wersji na 1.4.0 działa jeszcze poprzedni panel. Zaloguj się ponownie po tej aktualizacji. Pasek będzie widoczny przy kolejnych instalacjach.

## Aktualizacja w konsoli kontenera

Jako root **w kontenerze Kostki Server** wpisz

```bash
update
```

Wybierz **YES (Silent Mode)**, aby zobaczyć wynik, albo **YES (Verbose Mode)**, aby zobaczyć także dziennik usługi. **NO (Cancel Update)** kończy polecenie bez zmian.

**Kontenery utworzone przed 1.2.0** wymagają jednorazowego odświeżenia aktualizatora, także wtedy, gdy panel pokazuje już wersję 1.2.0. W konsoli kontenera jako root wykonaj

```bash
bash -c "$(curl -fsSL https://github.com/Kozik248/Kostki-Server/releases/latest/download/install.sh)" -- --enable-update
```

Ta opcja sprawdza podpis instalatora kluczem z kontenera i odświeża polecenie konsolowe oraz aktualizator. Następnie wpisz `update`. Jeśli inny program zajmuje nazwę `update`, pozostaje bez zmian. Użyj wtedy `kostki-update`. W środowisku bez `whiptail` dostępne jest menu tekstowe.

Wersja 1.2.0 i kolejne pobierają podpisane wydania panelu, katalogu, narzędzi i usług systemd. W kontenerze z samym panelem i katalogiem pliki gry są zbędne. [Zapis i wznowienie aktywnego świata](proxmox/README.md#zapis-świata-przed-aktualizacją) wymagają zgodnego eksportu gry.

**Aktualizacja z 1.0.0** — najpierw odśwież aktualizator jak wyżej. Dotychczasowa domena i adres Nginxa zostają zachowane. Dostęp lokalny wymaga dopuszczenia zaufanych urządzeń do portu 8080 na zaporze.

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
