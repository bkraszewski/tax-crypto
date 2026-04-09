# tax-crypto — kalkulator podatku od kryptowalut (PL, PIT-38)

Prosty skrypt liczący przychód, koszty i podatek 19% z odpłatnego zbycia walut wirtualnych (art. 30b ust. 1a ustawy o PIT) na podstawie eksportu transakcji z Revolut. Wynik mapuje się bezpośrednio do sekcji "krypto" w PIT-38 (Twój e-PIT).

## Co robi skrypt

- Wczytuje plik CSV z transakcjami (format Revolut: `Symbol, Type, Quantity, Price, Value, Fees, Date`).
- Filtruje tylko `Buy` / `Sell` (`Kupno` / `Sprzedaż`). Pozostałe typy (`Send`, `Receive`, `Stake`, `Unstake`, `Staking reward`, `Przelew wychodzący/przychodzący`) są pomijane — w polskim modelu nie generują przychodu ani kosztu (stake'owanie i transfery własne nie są zdarzeniem podatkowym; nagrody za staking dają przychód dopiero przy sprzedaży za fiat z kosztem 0).
- Dla każdej transakcji w walucie obcej (`USD`, `EUR`) pobiera kurs średni NBP z **ostatniego dnia roboczego poprzedzającego** transakcję (z automatycznym cofaniem na święta) — zgodnie z art. 11a PIT.
- Sumuje przychody (sprzedaże) i koszty (kupna + prowizje) z roku rozliczanego, dolicza koszty z lat ubiegłych z poprzedniego PIT-38, liczy dochód i 19% podatku.

## Jak wyeksportować dane z Revolut (WAŻNE — format ma znaczenie)

Revolut udostępnia **dwa różne** raporty crypto. Potrzebujesz tego pierwszego:

1. ✅ **Raw transaction history** (lista pojedynczych transakcji `Buy/Sell/Stake/...` z datami) — **TEN UŻYWAMY**.
   - Revolut → Crypto → wybrana waluta → Statement → eksport CSV za cały rok.
   - Kolumny: `Symbol, Type, Quantity, Price, Value, Fees, Date`.
2. ❌ **Tax / PnL report** (raport "matched lots" z kolumnami `Date acquired, Date sold, Cost basis, Gross proceeds, …`) — **NIE używać** dla polskiego PIT-38. To raport FIFO dopasowanych lotów, w którym **brakuje wszystkich kupna z roku podatkowego, które nie zostały sprzedane do końca roku**. Polski PIT wymaga wszystkich kosztów nabycia poniesionych w roku podatkowym, niezależnie od tego czy aktywo zostało sprzedane.

Jeśli używałeś też innych giełd (Binance, Kraken, …) — musisz dorzucić ich transakcje też. Skrypt aktualnie czyta jeden plik na raz, więc albo połącz CSV ręcznie zachowując ten sam format kolumn, albo uruchom skrypt osobno per giełda i zsumuj wyniki na PLN.

## Jak uruchomić

```bash
python3 tax_calculator.py
```

Wymaga `requests` (do pobierania kursów NBP). Jeśli brakuje:

```bash
pip3 install requests
```

Konfiguracja idzie przez plik `.env` (gitignorowany — Twoje realne dane nie trafią do repo). Skopiuj szablon i dostosuj:

```bash
cp .env.example .env
```

Zawartość `.env`:

```bash
CSV_FILE=crypto2025.csv   # plik z transakcjami (raw history z Revolut)
TAX_YEAR=2025             # rok rozliczany
CARRY_FORWARD=0           # poz. 38 z poprzedniego PIT-38 (jeśli pierwszy raz — 0)
```

Bez `.env` skrypt domyślnie czyta `sample.csv` za rok 2024 z carry-forward = 0 (żeby dało się go uruchomić od razu po sklonowaniu repo i zobaczyć przykładowy output).

### Skąd wziąć `carry_forward_from_previous_year`

To **kwota z poz. 38 PIT-38 za poprzedni rok** ("Koszty uzyskania przychodów poniesione w latach ubiegłych i niepotrącone w poprzednim roku podatkowym"). Znajdziesz ją w PDF-ie zeszłorocznego zeznania (Twój e-PIT → archiwum). Jeśli rozliczasz po raz pierwszy lub rok wcześniej nie było strat — wpisz `Decimal('0')`.

⚠️ Nie próbuj jej rekonstruować z historii kursów NBP — bierz wartość dosłownie z poprzedniego, złożonego PIT-38, bo właśnie ta kwota jest "legalnie utrwalona" jako Twój carry-forward.

## Jak przepisać wynik do PIT-38 (Twój e-PIT)

Skrypt drukuje sekcję taką:

```
Przychód (poz. 34):                                    12000.00 PLN
Koszty poniesione w roku XXXX (poz. 35):                3000.00 PLN
Koszty poniesione w latach ubiegłych (poz. 36):         2000.00 PLN
Dochód (podstawa opodatkowania) (poz. 37):              7000.00 PLN
Koszty do przeniesienia na kolejne lata (poz. 38):         0.00 PLN
Podatek należny (19% dochodu):                          1330.00 PLN
```

⚠️ **Numeracja pól w skrypcie jest historyczna (wersja PIT-38(15) z lat ~2020).** W aktualnej **PIT-38(18)** dla rozliczenia za 2025 r. krypto siedzi w **poz. 36–38 (i dalej)**, nie w 34–38. Mapowanie:

| Co drukuje skrypt | Pole w aktualnym Twój e-PIT (PIT-38(18)) |
|---|---|
| `Przychód (poz. 34)` | **Poz. 36** Przychód z odpłatnego zbycia walut wirtualnych |
| `Koszty poniesione w roku … (poz. 35)` | **Poz. 37** Koszty uzyskania przychodów |
| `Koszty poniesione w latach ubiegłych (poz. 36)` | **Poz. 38** Koszty z lat ubiegłych (zwykle Twój e-PIT już to pre-fillu​je z poprzedniego PIT-38 — sprawdź czy się zgadza) |
| `Dochód (poz. 37)` i `Podatek 19%` | wyliczane automatycznie przez Twój e-PIT — użyj ich tylko do cross-checku |

Twój e-PIT po `Zatwierdź` doliczy też ewentualne PIT-8C z domów maklerskich (akcje/ETF-y w sekcji C) — krypto i akcje są opodatkowane 19% **oddzielnie** (strat z jednego źródła nie można kompensować zyskiem z drugiego), ale lądują w tym samym PIT-38.

## Workflow rozliczenia (rok po roku)

1. Eksportuj CSV z Revolut za cały rok podatkowy (raw transaction history, nie PnL report).
2. Wyciągnij `poz. 38` z poprzedniego PIT-38 jako carry-forward.
3. Zaktualizuj `.env` (`CSV_FILE`, `TAX_YEAR`, `CARRY_FORWARD`).
4. `python3 tax_calculator.py`.
5. Przepisz dwie wartości (przychód, koszty bieżące) do Twój e-PIT, sprawdź czy carry-forward z lat ubiegłych jest pre-filled tą samą kwotą.
6. Twój e-PIT pokaże łączny podatek (krypto + ewentualne PIT-8C). Cross-check krypto-część z outputem skryptu.
7. Zatwierdź i zapłać przez **mikrorachunek podatkowy** (wygenerowany na podatki.gov.pl z PESEL/NIP) do **30 kwietnia** roku następnego. Tytuł: `PIT-38`.

## Rozliczanie wielu osób (np. Ty + małżonka)

Małżonkowie z dochodami z krypto rozliczają się **osobno** (nie ma wspólnego rozliczenia dla PIT-38). Najprościej:

- Trzymaj osobne pliki CSV per osoba: `crypto-osoba1-2025.csv`, `crypto-osoba2-2025.csv`.
- Trzymaj osobny carry-forward per osoba (każde ma własną historię poz. 38).
- Uruchom skrypt dwa razy, podmieniając trzy zmienne na górze `__main__`.

(Można też w przyszłości przerobić skrypt na CLI z argumentami `--file --year --carry`, ale na razie ręczna podmiana jest najszybsza.)

## Założenia i ograniczenia

- **Tylko transakcje krypto↔fiat** (Buy/Sell w Revolut). Crypto↔crypto (np. swap BTC→ETH) nie jest zdarzeniem podatkowym w PL i nie powinno występować w eksporcie Revolut Buy/Sell — ale jeśli używasz innej giełdy, sprawdź to ręcznie.
- **Stablecoiny (USDC, USDT)** są walutą wirtualną w rozumieniu polskiej ustawy → traktowane jak każde inne krypto. Konwersja USDC→USD = sprzedaż waluty wirtualnej za fiat = przychód.
- **Prowizje od sprzedaży** są ignorowane (nie pomniejszają przychodu ani nie są odliczalne) — odzwierciedla to interpretacje urzędowe, gdzie kosztem jest tylko wydatek na nabycie waluty wirtualnej.
- **Staking rewards** są pomijane przy otrzymaniu (nie generują przychodu) — przychód powstaje dopiero przy sprzedaży zestakowanej krypto za fiat, z kosztem nabycia 0.
- **NBP D-1**: kurs średni z ostatniego dnia roboczego poprzedzającego datę uzyskania przychodu / poniesienia kosztu (art. 11a PIT). Skrypt cofa się automatycznie przez święta.

## Disclaimer

To narzędzie pomocnicze, nie porada podatkowa. Sprawdź wynik samodzielnie i — przy bardziej złożonej historii (transakcje na wielu giełdach, airdropy, DeFi, NFT, derivaty, lending) — skonsultuj się z doradcą podatkowym. Autor nie ponosi odpowiedzialności za błędy w rozliczeniu.
