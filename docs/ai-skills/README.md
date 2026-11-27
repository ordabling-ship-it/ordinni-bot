# Notatki analityczne (nie handlują)

To jest adaptacja pomysłów z publicznego repozytorium [anthropics/financial-services](https://github.com/anthropics/financial-services) (licencja Apache 2.0). Nie wklejamy tamtych plików jeden do jednego. Opis jest po polsku i dotyczy tego bota.

To **nie jest wtyczka Claude**. W Codexie, w Cursorze i w zwykłym czacie czyta się plik Markdown i wypełnia brakujące pola. Nie zakładamy, że jakakolwiek wtyczka jest włączona.

Te notatki **nie zmieniają** parametrów, listy ETF-ów ani listy GPW i **nie składają zleceń**. Jak notatka się nie uda, stopy, limity, uzgodnienie z brokerem i raporty liczbowe działają dalej. Osobna komenda:

```bash
python -m gielda_bot research morning
```

Poranny cron jej nie woła.

Gdy danych nie ma, w notatce zostaje napis **BRAK DANYCH**. Nie wolno zgadywać liczby.

| Plik | Kiedy | Co robi |
|---|---|---|
| `morning-note.md` | przed sesją USA | krótka notatka na rano |
| `catalyst-calendar.md` | raz w tygodniu i rano | kalendarz zdarzeń makro i ETF |
| `thesis-tracker.md` | raz w tygodniu | czy hipoteza RSI(2) nadal się trzyma |
| `earnings-preview.md` | opcjonalnie | podgląd wyników spółek, nie sygnał |
| `idea-generation.md` | raz w miesiącu | pomysły do researchu, bez zmian w automacie |

W upstreamie jest skill `morning-note`, `catalyst-calendar`, `thesis-tracker` i `earnings-preview` w katalogu equity-research. Osobnego skillu `idea-generation` tam nie ma. Plik o pomysłach jest nasz i ma zostać tylko researchiem.
