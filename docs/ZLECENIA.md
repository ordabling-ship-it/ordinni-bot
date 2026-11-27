# Zlecenia i stopy

Ten opis jest dla właściciela.

## Jaki numer dostaje zlecenie

Każde nowe kupno ma numer złożony tylko z strategii, symbolu i daty sesji, na przykład `g2aE-SPY-20261123`. Dwa starty tego samego ranka liczą ten sam numer. Bot zapisuje go w bazie **zanim** wyśle zlecenie, jeśli baza jest włączona. Gdy czas odpowiedzi się urwie, bot najpierw pyta Alpaca o ten numer. Dopiero gdy zlecenia tam nie ma i błąd jest zwykłą odmową (złe dane), wolno uznać je za odrzucone. Gdy nie wiadomo, czy doszło, bot **nie wysyła go drugi raz** i blokuje ten symbol.

Stare numery, w których była jeszcze cena stopu i ryzyko, nadal da się odczytać. Nowych takich nie wysyłamy.

## Co się dzieje przy awarii

- Brak uprawnień albo błąd w treści zlecenia (kody 401, 403, 400, 422): bez ponawiania.
- Za dużo zapytań (429) albo awaria po stronie Alpaca (5xx) albo zerwane połączenie: kilka prób, z coraz dłuższą przerwą, ale z górną granicą. Potem sprawdzenie numeru zlecenia.
- Zlecenie odrzucone, anulowane albo częściowo wykonane zostaje zapisane. Częściowe wykonanie nie kończy tematu: stop ma obejmować tyle sztuk, ile naprawdę jest na koncie.

## Stop

Stop jest po stronie Alpaca (zlecenie OTO: kupno i od razu stop). Nie używamy zlecenia „tylko na otwarcie”, bo do takiego Alpaca nie pozwala doczepić stopu. Nie dokładamy stałego take-profit (bracket), bo ta strategia go nie ma.

**Stop nie gwarantuje ceny.** Przy luce w dół sprzedaż może być wyraźnie gorsza niż wpisany poziom.

Około 15–40 minut po otwarciu osobna faza `supervise` sprawdza, czy stop obejmuje całą pozycję, także po częściowym kupnie. Jeśli nie, bot zdejmuje wiszący stop, sprzedaje tyle sztuk, ile jest na koncie, i sprawdza, że nie została krótka pozycja. Jeśli tego nie potwierdzi, blokuje nowe wejścia.

Sprzedaż nigdy nie wychodzi, dopóki stop nadal wisi jako zlecenie otwarte. Inaczej stop mógłby sprzedać drugi raz i otworzyć krótką pozycję, a ta strategia krótkich nie robi.
