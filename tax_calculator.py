import csv
import os
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
import requests
import time


def load_dotenv(path='.env'):
    """Minimalny loader .env (bez zewnętrznych zależności).
    Wczytuje pary KEY=VALUE do os.environ. Linie puste i zaczynające się od # są pomijane.
    Wartości w cudzysłowach są obsługiwane. Istniejące zmienne środowiskowe nie są nadpisywane."""
    env_path = Path(path)
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        if '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value

# Prosty cache dla kursów NBP { (currency, date_str): rate }
nbp_rates_cache = {}

# --- Konfiguracja formatów ---
polish_months = {
    'sty': 'Jan', 'lut': 'Feb', 'mar': 'Mar', 'kwi': 'Apr', 'maj': 'May', 'cze': 'Jun',
    'lip': 'Jul', 'sie': 'Aug', 'wrz': 'Sep', 'paź': 'Oct', 'lis': 'Nov', 'gru': 'Dec'
}

transaction_types_map = {
    'EN': {'buy': 'Buy', 'sell': 'Sell', 'valid': ['Buy', 'Sell']},
    'PL': {'buy': 'Kupno', 'sell': 'Sprzedaż', 'valid': ['Kupno', 'Sprzedaż']}
}
# -----------------------------

def clean_numeric_value(value_str, lang='EN'):
    """Usuwa symbole walut i separatory tysięcy, zamienia separator dziesiętny zależnie od języka."""
    if not value_str:
        return Decimal('0.0')
    # Usuń symbole walut (€, $, PLN)
    cleaned = re.sub(r'[€$]|PLN', '', value_str).strip()

    if lang == 'PL':
        # W PL: usuń spacje (zwykłe i niełamliwe) jako sep. tysięcy, zamień przecinek na kropkę
        cleaned = cleaned.replace('\u00A0', '') # Usuń spacje niełamliwe (NBSP)
        cleaned = cleaned.replace(' ', '')    # Usuń zwykłe spacje
        cleaned = cleaned.replace(',', '.')    # Zamień przecinek na kropkę
    else: # Domyślnie EN
        # W EN: usuń przecinki jako sep. tysięcy (kropka jest już poprawna)
        cleaned = cleaned.replace(',', '')

    # Konwertuj na Decimal
    try:
        return Decimal(cleaned)
    except Exception as e:
        print(f"Błąd konwersji wartości '{value_str}' (po czyszczeniu: '{cleaned}', lang: {lang}) na Decimal: {e}")
        return Decimal('0.0')

def parse_date(date_str, lang='EN'):
    """Parsuje datę w formacie angielskim lub polskim."""
    if not date_str:
        return None
    try:
        if lang == 'PL':
            # Format PL: "23 sty 2022, 10:57:23"
            # 1. Zamień polski miesiąc na angielski
            for pl_month, en_month in polish_months.items():
                date_str = date_str.replace(pl_month, en_month)
            # 2. Sparsuj używając formatu %d %b %Y, %H:%M:%S
            return datetime.strptime(date_str, '%d %b %Y, %H:%M:%S')
        else: # Domyślnie EN
            # Format EN: "Sep 24, 2021, 1:19:31 PM"
            return datetime.strptime(date_str, '%b %d, %Y, %I:%M:%S %p')
    except ValueError:
        # Spróbuj drugiego formatu jako fallback (np. EN dla PL i vice versa)?
        # Na razie logujemy błąd
        print(f"Błąd parsowania daty '{date_str}' (lang: {lang}): Nie pasuje do oczekiwanego formatu.")
        return None
    except Exception as e:
        print(f"Nieoczekiwany błąd parsowania daty '{date_str}' (lang: {lang}): {e}")
        return None

def get_currency_from_value(value_str):
    """Wykrywa walutę na podstawie symbolu w stringu."""
    if not value_str:
        return None
    if '€' in value_str:
        return 'EUR'
    elif '$' in value_str:
        return 'USD'
    elif 'PLN' in value_str:
        return 'PLN'
    # Domyślnie lub jeśli nie ma symbolu - można założyć PLN lub wymagać doprecyzowania
    # Na razie zwrócimy None, jeśli nie wykryto symbolu
    return None

def get_previous_business_day(date_obj):
    """Znajduje ostatni dzień roboczy poprzedzający podaną datę."""
    previous_day = date_obj - timedelta(days=1)
    # Cofaj się, dopóki nie znajdziesz dnia roboczego (poniedziałek=0, niedziela=6)
    while previous_day.weekday() >= 5: # 5 = sobota, 6 = niedziela
        previous_day -= timedelta(days=1)
    return previous_day

def get_nbp_rate(currency_code, transaction_date, cache, max_retries=5):
    """Pobiera średni kurs NBP dla danej waluty z dnia roboczego poprzedzającego transakcję.
    W przypadku błędu 404 próbuje cofać się o kolejne dni robocze."""
    if currency_code == 'PLN':
        return Decimal('1.0')

    current_date_to_check = transaction_date

    for attempt in range(max_retries):
        target_date_obj = get_previous_business_day(current_date_to_check)
        target_date_str = target_date_obj.strftime('%Y-%m-%d')

        cache_key = (currency_code, target_date_str)
        if cache_key in cache:
            # print(f"Cache hit for {currency_code} on {target_date_str}")
            return cache[cache_key]

        # print(f"Attempt {attempt + 1}/{max_retries}: Cache miss for {currency_code} on {target_date_str}, fetching from NBP...")
        nbp_api_url = f"http://api.nbp.pl/api/exchangerates/rates/A/{currency_code}/{target_date_str}/?format=json"

        try:
            time.sleep(0.1) # Małe opóźnienie
            response = requests.get(nbp_api_url, timeout=10)
            response.raise_for_status() # Rzuci wyjątkiem dla błędów HTTP 4xx/5xx

            # Sukces!
            data = response.json()
            rate = Decimal(str(data['rates'][0]['mid']))
            cache[cache_key] = rate # Zapisz w cache
            # print(f"Successfully fetched rate for {currency_code} on {target_date_str} (attempt {attempt + 1})")
            return rate

        except requests.exceptions.Timeout:
            print(f"BŁĄD KRYTYCZNY: Timeout podczas pobierania kursu dla {currency_code} z dnia {target_date_str} (próba {attempt + 1}). Przerywanie.")
            return None # Przerywamy przy timeout
        except requests.exceptions.RequestException as e:
            if e.response is not None and e.response.status_code == 404:
                # Błąd 404 - kursu nie było, próbujemy dalej z wcześniejszym dniem
                print(f"INFO: Brak kursu NBP (404) dla {currency_code} z dnia {target_date_str} (próba {attempt + 1}). Próbuję wcześniejszy dzień...")
                current_date_to_check = target_date_obj # Ustawiamy datę do następnej próby
                # Kontynuujemy pętlę
            else:
                # Inny błąd HTTP lub brak odpowiedzi - przerywamy
                status_code = e.response.status_code if e.response is not None else "Brak"
                error_text = e.response.text if e.response is not None else str(e)
                print(f"BŁĄD KRYTYCZNY HTTP/Sieciowy: Problem z zapytaniem NBP dla {currency_code} z dnia {target_date_str} (próba {attempt + 1}). Status: {status_code}. Treść: {error_text}. Przerywanie.")
                return None # Przerywamy przy innych błędach HTTP/sieciowych
        except (KeyError, IndexError, ValueError) as e:
            print(f"BŁĄD KRYTYCZNY PARSOWANIA: Problem z odpowiedzią JSON z NBP dla {currency_code} z dnia {target_date_str} (próba {attempt + 1}): {e}. Przerywanie.")
            return None # Przerywamy przy błędach parsowania
        except Exception as e:
            print(f"NIESPODZIEWANY BŁĄD KRYTYCZNY podczas pobierania kursu NBP dla {currency_code} z dnia {target_date_str} (próba {attempt + 1}): {e}. Przerywanie.")
            return None # Przerywamy przy innych błędach

    # Jeśli pętla zakończyła się bez sukcesu po max_retries
    print(f"BŁĄD KRYTYCZNY: Nie udało się znaleźć kursu NBP dla {currency_code} sprzed {transaction_date.strftime('%Y-%m-%d')} po {max_retries} próbach cofania się.")
    return None

def load_and_filter_transactions(file_path):
    """Wczytuje transakcje z pliku CSV, wykrywa format (PL/EN),
       filtruje 'Buy'/'Sell' ('Kupno'/'Sprzedaż'), czyści i parsuje dane."""
    transactions = []
    detected_lang = 'EN' # Domyślnie angielski

    # Krok 1: Wykrywanie języka na podstawie pierwszych kilku wierszy danych
    try:
        with open(file_path, mode='r', encoding='utf-8') as csvfile_detect:
            reader_detect = csv.DictReader(csvfile_detect)
            rows_to_check = 5
            for i, row in enumerate(reader_detect):
                if i >= rows_to_check:
                    break
                type_val = row.get('Type', '').strip()
                if type_val in transaction_types_map['PL']['valid']:
                    detected_lang = 'PL'
                    print(f"INFO: Wykryto polski format danych (na podstawie typu: '{type_val}')")
                    break # Wystarczy jeden dowód
            if detected_lang == 'EN':
                 print("INFO: Nie wykryto polskiego formatu, przyjęto angielski.")

    except Exception as e:
        print(f"Ostrzeżenie: Nie udało się automatycznie wykryć języka pliku {file_path}. Błąd: {e}. Przyjmuję domyślny (EN)." )
        detected_lang = 'EN' # W razie błędu wracamy do EN

    # Krok 2: Właściwe przetwarzanie pliku z użyciem wykrytego języka
    valid_types = transaction_types_map[detected_lang]['valid']
    print(f"INFO: Przetwarzanie pliku '{file_path}' w trybie '{detected_lang}'. Akceptowane typy: {valid_types}")

    try:
        with open(file_path, mode='r', encoding='utf-8') as csvfile:
            reader = csv.DictReader(csvfile)
            for row_num, row in enumerate(reader, start=1): # Dodajemy numer wiersza do logów
                transaction_type = row.get('Type', '').strip()

                # Filtrowanie tylko poprawnych typów dla danego języka
                if transaction_type in valid_types:
                    currency = None
                    for field in ['Price', 'Value', 'Fees']:
                        val_str = row.get(field)
                        if val_str:
                            currency = get_currency_from_value(val_str)
                            if currency:
                                break
                    if not currency:
                        value_num = clean_numeric_value(row.get('Value'), lang=detected_lang)
                        if value_num == Decimal('0.0'):
                             print(f"Ostrzeżenie [Wiersz {row_num}]: Wykryto zerową wartość i brak symbolu waluty: {row}. Pomijanie.")
                        else:
                             print(f"BŁĄD KRYTYCZNY [Wiersz {row_num}]: Nie można wykryć waluty dla transakcji z niezerową wartością: {row}. Pomijanie.")
                        continue

                    parsed_date = parse_date(row.get('Date'), lang=detected_lang)
                    if not parsed_date:
                        print(f"Ostrzeżenie [Wiersz {row_num}]: Nie można sparsować daty: {row}. Pomijanie.")
                        continue

                    try:
                        value_cleaned = clean_numeric_value(row.get('Value'), lang=detected_lang)
                        fees_cleaned = clean_numeric_value(row.get('Fees'), lang=detected_lang)
                        quantity_cleaned = clean_numeric_value(row.get('Quantity'), lang=detected_lang)
                        price_cleaned = clean_numeric_value(row.get('Price'), lang=detected_lang)

                        # Mapowanie typu PL/EN na uniwersalny 'Buy'/'Sell'
                        universal_type = 'Buy' if transaction_type == transaction_types_map[detected_lang]['buy'] else 'Sell'

                        transaction = {
                            'symbol': row.get('Symbol'),
                            'type': universal_type, # Używamy uniwersalnego typu
                            'quantity': quantity_cleaned,
                            'price_per_unit': price_cleaned,
                            'value': value_cleaned,
                            'fees': fees_cleaned,
                            'currency': currency,
                            'date': parsed_date,
                            'original_type': transaction_type # Zachowujemy oryginalny typ dla informacji
                        }
                        transactions.append(transaction)
                    except Exception as e:
                        print(f"Błąd przetwarzania wiersza {row_num}: {row}. Błąd: {e}")
                # else: # Opcjonalnie: Logowanie pominiętych typów transakcji
                    # if transaction_type: # Jeśli typ nie jest pusty
                       # print(f"INFO [Wiersz {row_num}]: Pomijanie transakcji typu '{transaction_type}'")

    except FileNotFoundError:
        print(f"Błąd: Plik '{file_path}' nie został znaleziony.")
        return []
    except Exception as e:
        print(f"Wystąpił nieoczekiwany błąd podczas wczytywania pliku '{file_path}': {e}")
        return []

    transactions.sort(key=lambda x: x['date'])
    return transactions

def calculate_tax(processed_transactions, tax_year, previous_years_carry_forward=Decimal('0')):
    """Oblicza podatek dochodowy z kryptowalut na podstawie przetworzonych transakcji i roku podatkowego.

    previous_years_carry_forward: kwota z poz. 38 (dawniej poz. 38, obecnie też poz. 38
    w PIT-38(18)) z PIT-38 za poprzedni rok – koszty uzyskania przychodów poniesione
    w latach ubiegłych i niepotrącone w poprzednim roku podatkowym.
    """

    income_current_year = Decimal('0.0')
    costs_current_year = Decimal('0.0')

    for tx in processed_transactions:
        # Pomijamy transakcje, dla których nie udało się pobrać kursu NBP
        if tx['value_pln'] is None or tx['fees_pln'] is None:
            print(f"INFO: Pomijanie transakcji w obliczeniach podatkowych z powodu braku kursu NBP: {tx}")
            continue

        if tx['date'].year != tax_year:
            continue

        if tx['type'] == 'Buy':
            costs_current_year += tx['value_pln'] + tx['fees_pln']
        elif tx['type'] == 'Sell':
            income_current_year += tx['value_pln']

    costs_previous_years = previous_years_carry_forward

    # Obliczenia zgodne z PIT-38 sekcja E
    total_costs_relevant = costs_current_year + costs_previous_years
    income_minus_costs = income_current_year - total_costs_relevant

    taxable_income = max(Decimal('0.0'), income_minus_costs)
    costs_to_carry_forward = max(Decimal('0.0'), -income_minus_costs)
    tax_due = (taxable_income * Decimal('0.19')).quantize(Decimal('0.01'))

    results = {
        'tax_year': tax_year,
        'income_b_34': income_current_year.quantize(Decimal('0.01')),
        'costs_current_c_35': costs_current_year.quantize(Decimal('0.01')),
        'costs_previous_d_36': costs_previous_years.quantize(Decimal('0.01')),
        'taxable_income_e_37': taxable_income.quantize(Decimal('0.01')),
        'costs_to_carry_f_38': costs_to_carry_forward.quantize(Decimal('0.01')),
        'tax_due': tax_due
    }

    return results

# Przykład użycia:
if __name__ == "__main__":
    # Wybierz plik wejściowy:
    # Konfiguracja czytana z .env (skopiuj .env.example -> .env i dostosuj).
    # Domyślnie korzysta z sample.csv żeby skrypt dało się uruchomić od razu po klonie repo.
    load_dotenv()
    csv_file = os.environ.get('CSV_FILE', 'sample.csv')
    tax_year_to_calculate = int(os.environ.get('TAX_YEAR', '2024'))
    # Poz. 38 z PIT-38 za poprzedni rok (koszty do przeniesienia).
    # Jeśli rozliczasz po raz pierwszy lub w zeszłym roku nie było strat — zostaw 0.
    carry_forward_from_previous_year = Decimal(os.environ.get('CARRY_FORWARD', '0'))

    print(f"Analiza pliku: {csv_file}")
    processed_transactions = load_and_filter_transactions(csv_file)

    print(f"\nPrzetworzono wstępnie {len(processed_transactions)} transakcji typu 'Buy'/'Sell' (lub 'Kupno'/'Sprzedaż').")
    print("Pobieranie kursów NBP dla transakcji w walutach obcych...")

    # Pobieranie kursów NBP (bez zmian w logice, tylko używa przetworzonych transakcji)
    final_transactions = []
    errors_fetching_rate = 0
    for tx in processed_transactions:
        if tx['currency'] != 'PLN':
            rate = get_nbp_rate(tx['currency'], tx['date'], nbp_rates_cache)
            if rate:
                tx['nbp_rate'] = rate
                tx['value_pln'] = (tx['value'] * rate).quantize(Decimal('0.01'))
                tx['fees_pln'] = (tx['fees'] * rate).quantize(Decimal('0.01'))
            else:
                print(f"OSTRZEŻENIE: Nie udało się pobrać kursu NBP dla transakcji: {tx}")
                tx['nbp_rate'] = None
                tx['value_pln'] = None # Kluczowe dla późniejszego pominięcia w obliczeniach podatku
                tx['fees_pln'] = None
                errors_fetching_rate += 1
        else:
            tx['nbp_rate'] = Decimal('1.0')
            tx['value_pln'] = tx['value']
            tx['fees_pln'] = tx['fees']
        final_transactions.append(tx)

    print("\nZakończono pobieranie kursów NBP.")
    if errors_fetching_rate > 0:
        print(f"UWAGA: Wystąpiły błędy podczas pobierania {errors_fetching_rate} kursów NBP.")

    # Wyświetl kilka pierwszych przetworzonych transakcji z wartościami PLN
    print("\nPrzykładowe finalnie przetworzone transakcje:")
    for tx in final_transactions[:5]:
        print(tx)

    # Obliczanie podatku (bez zmian w logice funkcji calculate_tax)
    print(f"\nObliczanie podatku dla roku {tax_year_to_calculate}...")
    tax_results = calculate_tax(final_transactions, tax_year_to_calculate, carry_forward_from_previous_year)

    # Wyświetlanie wyników (bez zmian)
    # ... (reszta kodu wyświetlającego wyniki)
    print("\n--- WYNIKI OBLICZEŃ PODATKOWYCH (symulacja PIT-38 sekcja E) ---")
    print(f"Rok podatkowy: {tax_results['tax_year']}")
    print("----------------------------------------------------------------")
    print(f"Przychód (poz. 34):                             {tax_results['income_b_34']:>15} PLN")
    print(f"Koszty poniesione w roku {tax_results['tax_year']} (poz. 35):      {tax_results['costs_current_c_35']:>15} PLN")
    print(f"Koszty poniesione w latach ubiegłych (poz. 36): {tax_results['costs_previous_d_36']:>15} PLN")
    print("----------------------------------------------------------------")
    print(f"Dochód (podstawa opodatkowania) (poz. 37):   {tax_results['taxable_income_e_37']:>15} PLN")
    print(f"Koszty do przeniesienia na kolejne lata (poz. 38): {tax_results['costs_to_carry_f_38']:>12} PLN")
    print("----------------------------------------------------------------")
    print(f"Podatek należny (19% dochodu):                {tax_results['tax_due']:>15} PLN")
    print("----------------------------------------------------------------")

    # Sprawdzenie, czy były błędy NBP, które mogły wpłynąć na wynik
    if errors_fetching_rate > 0:
        print(f"\nUWAGA: Obliczenia wykonano pomijając {errors_fetching_rate} transakcje,")
        print("       dla których nie udało się pobrać kursu NBP. Może to wpłynąć na dokładność wyniku.")
