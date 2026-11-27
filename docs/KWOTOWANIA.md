# Kwotowania przed otwarciem

Ten tekst jest dla właściciela. Nie zmienia ryzyka: dalej 0,25% na transakcję, stop przy każdym kupnie, te same limity dnia, tygodnia i obsunięcia.

## Co się stało

Ręczny start 23 listopada 2026 o 05:18 UTC (ponad 9 godzin przed otwarciem) skończył się kodem błędu. W logu było: kwotowania nieświeże oraz „poza oknem przed otwarciem”. O tej godzinie bot i tak nie ma prawa nic wysłać. To informacja, nie awaria. Powtórka w nocy nie powinna wyglądać jak zepsuty cron.

Prawdziwy problem zostaje błędem: rozjazd salda, brak wczorajszej świecy, błąd API, obsunięcie 10%.

## Dlaczego 45 minut psuło każdy zimowy ranek

Poranny cron stoi na 13:20 UTC.

- Latem jest wtedy 9:20 w Nowym Jorku, około 10 minut przed otwarciem.
- Zimą jest wtedy 8:20, około 70 minut przed otwarciem.

Bot czyta darmowy strumień IEX. Alpaca opisuje go tak: to notowania tylko z giełdy IEX, nie z całego rynku. IEX w rozszerzonych godzinach działa mniej więcej od 8:00 do 17:00 czasu Nowego Jorku i wiele papierów prawie się tam nie rusza. Pracownik Alpaca pisze też, że przed sesją bid i ask potrafią być zerem, czyli „dziś jeszcze nie ma kwotowania”. Endpoint ostatniego kwotowania oddaje ostatni druk, jaki doszedł, także z wczoraj.

O 8:20 zimą ten ostatni druk dla części ETF-ów jest z wczorajszego zamknięcia (16:00). To jest około 16 godzin, nie 45 minut. W poniedziałek ostatni druk bywa z piątku. Reguła „nie starsze niż 45 minut” zatrzymałaby nowe kupna prawie każdego zimowego ranka, choć sygnał wcale nie pochodzi z tego kwotowania.

## Z czego naprawdę jest sygnał

Test historyczny liczy sygnał na **zamkniętej świecy wczoraj**. Wejście jest na **otwarciu dzisiaj**, zleceniem rynkowym, które czeka na otwarcie i od razu ma stop u brokera. Kwotowanie przed otwarciem służy tylko do dwóch rzeczy: oszacować wielkość pozycji i pominąć wejście, jeśli cena jest już za stopem. Prawdziwą ochroną jest stop na giełdzie, nie świeżość bid/ask sprzed świtu.

## Nowa reguła, tylko przed otwarciem

1. Wczorajsza świeca dzienna musi być. Jak jej nie ma, albo obrót jest zero, nowych kupien nie ma. To się nie luzuje.
2. Kwotowanie (bid i ask większe od zera) może być z poprzedniej sesji regularnej albo nowsze: z wczorajszego dnia od 9:30 czasu Nowego Jorku, z handlu po sesji, z nocy albo z dzisiejszego pre-marketu.
3. Kwotowanie starsze niż ta poprzednia sesja — na przykład z dnia jeszcze wcześniejszego — dalej blokuje wejścia. To jest ten przypadek „sprzed dwóch dni”.
4. Poza oknem 90 minut przed otwarciem bot nic nie wysyła i kończy pracę kodem 0, o ile nie ma osobnej awarii.

Limity ryzyka są te same. Zlecenie dalej jest rynkowe na otwarcie, ze stopem po stronie Alpaca. Stop nie gwarantuje ceny przy luce. Jeśli kwotowanie jest dopiero z wczorajszego zamknięcia, bot może nie widzieć nocnej luki; stop na otwarciu i tak jest założony razem z kupnem.
