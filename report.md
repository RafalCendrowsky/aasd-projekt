# Raport B: Projekt systemu wieloagentowego SkillPath

Przedmiot: Agentowe i Aktorowe Systemy Decyzyjne (AASD)  
Metodologia: Gaia (analiza i projektowanie systemów wieloagentowych) + BPMN 2.0  
Uzupełnienie: mapowanie komunikacji na FIPA-Request  


> Raport przedstawia projekt systemu SkillPath: jego zakres i wymagania funkcjonalne, architekturę wieloagentową opisaną z użyciem Gaia, procesy BPMN oraz projekt komunikacji FIPA. Założenia projektowe są odróżnione od wyników badań i działającej implementacji.

## Spis treści

1. Projekt i zakres SkillPath
2. Wymagania funkcjonalne
3. Architektura systemu
4. Metodologia Gaia: zastosowanie w SkillPath
5. Model interakcji Gaia: rejestr protokołów
6. Gaia: modele fazy projektowania
7. BPMN 2.0: zaprojektowane procesy
8. FIPA: projekt komunikacji międzyagentowej

`R1–R6` oznaczają role Gaia, `A0–A3` typy agentów, `Z01–Z04` interakcje z użytkownikiem, `W01–W08` interakcje ról wewnątrz A0, a `M01–M06` interakcje między odrębnymi agentami. Nazwy protokołów są identyczne w diagramach i tabelach.

---

## 1. Projekt i zakres SkillPath

### 1.1. Cel i użytkownicy

SkillPath jest przeznaczony dla osób z doświadczeniem zawodowym w branżach specjalistycznych, m.in. takich jak IT. Ma pomagać w rozwijaniu kompetencji, zmianie specjalizacji lub branży oraz znajdowaniu nowych ścieżek zawodowych. Przy planowaniu nauki i tworzeniu dopasowanej ścieżki rozwoju system bierze pod uwagę wcześniejszą wiedzę i kompetencje przydatne w nowych obszarach.

### 1.2. Problem i założenia

Punktem wyjścia jest trudność w nauce oraz samorozwoju w specjalistycznych dziedzinach. Trzeba wybrać kierunek rozwoju, określić własne braki lub luki kompetencyjne, przygotować plan nauki uwzględniający te braki i finalnie zebrać odpowiednie zasoby. Łączenie wniosków z różnych narzędzi może utrudniać organizację nauki i dobór materiałów, a także opóźniać kolejne działania.

Inspiracją do projektu było doświadczenie programisty Java/Spring Boot przygotowującego się do rozmowy rekrutacyjnej wymagającej zaawansowanego Kotlina. Znał podstawy, ale chciał pogłębić m.in. `Kotlin Coroutines`, `Channels`, `CoroutineScope`, `SupervisorScope` i zagadnienia współbieżności. Dostępne materiały często zaczynały od znanych mu tematów, a korzystając z ogólnego czatu, musiał sam organizować zadania i oceniać postępy.

Hipoteza H1 zakłada, że osoby chcące zmienić lub poszerzyć kompetencje zawodowe mają trudności z zachowaniem ciągłości rozwoju, gdy samodzielnie interpretują i przenoszą ustalenia między jego etapami. Może to zwiększać wysiłek organizacyjny, skłaniać do odkładania działań albo prowadzić do przerwania nauki. Do sprawdzenia hipotezy zaplanowano osiem wywiadów jakościowych: cztery z osobami znającymi kierunek rozwoju i cztery z osobami, które dopiero go poszukują.

Za wstępne wsparcie H1 przyjęto sytuację, w której co najmniej pięć osób opisze konkretne trudności z przechodzeniem między etapami oraz ich odczuwalne konsekwencje. Próg jest założeniem, a nie wynikiem badania.

### 1.3. Zakres rozwiązania i MVP

Proces zaczyna się od ustalenia, czy użytkownik zna już cel zawodowy, i zebrania informacji o jego doświadczeniu oraz preferencjach. System analizuje zainteresowania i istniejące kompetencje użytkownika, na podstawie których przedstawia możliwe kierunki albo doprecyzowuje wskazany cel. Następnie system wskazuje potencjalne luki w wiedzy lub kompetencjach użytkownika, ustala preferowaną formę nauki i przygotowuje plan rozwoju. Wszystkie ustalenia zapisuje w profilu, aby wykorzystać je w kolejnych krokach.

MVP obejmuje dialog z użytkownikiem, zbieranie informacji, analizę zainteresowań i kompetencji, wybór kierunku, przygotowanie planu, prowadzenie profilu oraz aktualizację rekomendacji po zmianie danych. Ścieżka nauki powinna uwzględniać dotychczasowe doświadczenie i kompetencje możliwe do wykorzystania w nowym obszarze. System powinien także sprawdzić i zweryfikować zadeklarowane kompetencje użytkownika.

Poza podstawowym MVP pozostają automatyczne ćwiczenia, ocena kodu lub innych zadań, obiektywny egzamin kompetencyjny, monitorowanie regularnej aktywności oraz dynamiczne modyfikowanie programu na podstawie wyników nauki. Konkretne kursy i zasoby zewnętrzne system proponuje po sprawdzeniu, czy istnieją i są dostępne.

---

## 2. Wymagania funkcjonalne (RF-01–RF-15)

Poniższy rejestr określa funkcje przewidziane dla projektowanego systemu i stanowi punkt wyjścia do opisu ról Gaia.

| ID | Kategoria | Wymaganie |
|---|---|---|
| RF-01 | Interakcja | Umożliwić rozpoczęcie procesu z określeniem, czy użytkownik zna już pożądany kierunek rozwoju, czy go poszukuje. |
| RF-02 | Interakcja | Zebrać informacje o doświadczeniu zawodowym, umiejętnościach i historii kariery. |
| RF-03 | Interakcja | Przeprowadzić analizę zainteresowań, preferencji zawodowych i motywacji. |
| RF-04 | Interakcja | Doprecyzować niejasne stwierdzenia lub preferencje użytkownika|
| RF-05 | Analiza | Rozpoznać deklarowane kompetencje oraz umiejętności przydatne w innych obszarach. |
| RF-06 | Analiza | Analizować zainteresowania w celu wskazania potencjalnych kierunków rozwoju. |
| RF-07 | Analiza | Identyfikować potencjalne luki kompetencyjne względem wybranego celu. |
| RF-08 | Wybór kierunku | Przedstawić możliwe kierunki z uzasadnieniem na podstawie połączonych analiz. |
| RF-09 | Wybór kierunku | Umożliwić użytkownikowi wybór, zatwierdzenie lub zmianę kierunku. |
| RF-10 | Personalizacja | Ustalić oczekiwaną formę wsparcia, np. roadmapę, plan, listę materiałów lub rekomendację kształcenia. |
| RF-11 | Rekomendacje | Generować rekomendacje na podstawie celu, kompetencji, luk i preferencji. |
| RF-12 | Rekomendacje | Generować uporządkowaną ścieżkę nauki z uwzględnieniem umiejętności już posiadanych. |
| RF-13 | Rekomendacje | Proponować konkretne materiały edukacyjne pod warunkiem weryfikacji ich istnienia i dostępności. |
| RF-14 | Ciągłość | Przechowywać i aktualizować ustrukturyzowany profil użytkownika. |
| RF-15 | Ciągłość | Ponownie wykorzystywać ustalenia z wcześniejszych etapów i modyfikować rekomendacje po zmianach profilu. |

RF-01–RF-12 oraz RF-14–RF-15 mają priorytet P0 i należą do podstawowego przebiegu MVP. RF-13 otrzymało priorytet P1 ze względu na konieczność dodatkowego mechanizmu wyszukiwania i weryfikacji źródeł.

---

## 3. Architektura systemu

### 3.1. Podział na role i agentów

W projekcie zdefiniowano sześć ról Gaia rozdzielonych między cztery typy agentów. Orkiestrator realizuje role dialogu, koordynacji i zarządzania profilem. Pozostałe role przypisano wyspecjalizowanym agentom:

| Rola | Nazwa Gaia | Odpowiedzialność | Typ agenta |
|---|---|---|---|
| R1 | `DIALOGUE_HANDLER` | Odbiór wypowiedzi, zadawanie pytań, prezentacja wyników | A0 `OrchestratorAgent` |
| R2 | `ANALYSIS_COORDINATOR` | Rozpoznawanie intencji, delegowanie, integracja wyników, sterowanie procesem | A0 |
| R3 | `PROFILE_MANAGER` | Trwały profil, odczyt, zapis i kontrola spójności | A0 |
| R4 | `INTEREST_ANALYST` | Analiza zainteresowań, motywacji i możliwych kierunków | A1 `InterestAgent` |
| R5 | `COMPETENCY_ANALYST` | Analiza doświadczenia, umiejętności, transferowalności i luk | A2 `CompetencyAgent` |
| R6 | `RECOMMENDATION_PLANNER` | Przygotowanie planów, roadmap i rekomendacji | A3 `RecommendationAgent` |


### 3.2. Model zależności

```mermaid
flowchart TB
    U[Użytkownik] <--> A0[Agent 0: OrchestratorAgent\nR1 + R2 + R3]
    A0 <-->|InterestRequest / InterestResult| A1[Agent 1: InterestAgent\nR4]
    A0 <-->|CompetencyRequest / CompetencyResult| A2[Agent 2: CompetencyAgent\nR5]
    A0 <-->|PlanRequest / PlanResult| A3[Agent 3: RecommendationAgent\nR6]
```

Rysunek przedstawia poglądowy układ agentów i ich zależności. Procesy opisano osobno za pomocą diagramów BPMN 2.0.

### 3.3. Podejście do stanu użytkownika

Stan użytkownika opisuje trwały `UserProfile`, obejmujący co najmniej następujące kategorie danych:

| Zasób / pole | Znaczenie |
|---|---|
| `userId`, `sessionId` | Identyfikacja osoby i sesji |
| `profileVersion` | Numer wersji profilu|
| Doświadczenie zawodowe | Branża, stanowiska, opis dotychczasowych zadań |
| Deklarowane kompetencje | Umiejętności opisane przez użytkownika, z oznaczeniem poziomu pewności |
| Kompetencje transferowalne | Umiejętności możliwe do wykorzystania w nowym obszarze |
| Zainteresowania i preferencje | Motywacje, typy zadań, preferencje zawodowe |
| Cel / `SelectedDirection` | Wybrany i potwierdzony kierunek |
| Potencjalne luki | Różnice względem kompetencji wymaganych w danym kierunku |
| Preferencje formy wsparcia | Roadmapa, plan, materiały, poziom szczegółowości |
| Raporty i rekomendacje | Wyniki agentów, wykorzystane założenia i statusy |

Workery przekazują wyniki koordynatorowi. Rola R3 zapisuje je w trwałym profilu.

Przedstawienie rekomendacji wymaga sprawdzenia, czy odnosi się do aktualnej wersji profilu. W razie potrzeby system ponownie ją przelicza.

### 3.4. Uzasadnienie wieloagentowości i ograniczenia

Podział pozwala osobno rozwijać i testować analizę zainteresowań, kompetencji oraz planowanie. W MVP Agent 0 centralizuje koordynację, co upraszcza zarządzanie przepływem, ale może prowadzić do powstania wąskiego gardła.

---

## 4. Metodologia Gaia: zastosowanie w SkillPath

### 4.1 Model środowiska

Środowisko obejmuje zasoby `UserProfile`, `UserMessage`, `InterestReport`, `CompetencyReport`, `IntegratedAnalysis`, `DevelopmentDirection` i `RecommendationResult`. Model wskazuje, kto może je odczytywać, modyfikować lub wytwarzać. W projekcie repozytorium profilu jest jedynym trwałym źródłem aktualnego stanu użytkownika.

### 4.2. Schematy ról (Role Schemas)

#### R1: DIALOGUE_HANDLER

R1 prowadzi dialog z użytkownikiem i prezentuje przygotowane wyniki. Obsługuje protokoły Z01–Z04 i W01–W04, a jej lokalne aktywności to `ValidateMessage` i `PrepareDisplayContent`. Odczytuje dostarczone `UserMessage`, `PresentationInstruction` i `SessionId`, aktualizuje `DialogueSessionState` oraz tworzy `ForwardedUserMessage`.

Liveness (zapis skrócony):

```text
DIALOGUE_HANDLER =
  ( Z01 . ValidateMessage . W01
  | W02 . PrepareDisplayContent . Z02
  | W03 . PrepareDisplayContent . Z03
  | W04 . PrepareDisplayContent . Z04 )*
```

Warunki bezpieczeństwa wymagają zidentyfikowanej sesji i zgodności prezentowanego wyniku z użytkownikiem. R1 zachowuje znaczenie zatwierdzonych informacji otrzymanych od R2.

#### R2: ANALYSIS_COORDINATOR

R2 klasyfikuje intencje, steruje procesem, zleca analizy, integruje raporty i wybiera następny krok. Obsługuje protokoły W01–W08 i M01–M06. Jej aktywności lokalne to `ClassifyIntent`, `IntegrateResults`, `AssessCompleteness` i `ValidatePlan`. Rola odczytuje `ForwardedUserMessage`, `ProfileSnapshot`, `InterestReport`, `CompetencyReport` i `RecommendationResult`. Aktualizuje `ProcessState` oraz tworzy `IntegratedAnalysis` i `ProfileUpdate`.

Liveness (główne warianty):

```text
ANALYSIS_COORDINATOR =
  ( W01 . ClassifyIntent . W05 . W06 . [W07 . W08] .
    (DISCOVERY | TARGET_PATH | W02) )*

DISCOVERY =
  ( (M01 . M02) || (M03 . M04) ) .
  IntegrateResults . AssessCompleteness . (W02 | W03)

TARGET_PATH =
  M03 . M04 . AssessCompleteness .
  ( W02 | M05 . M06 . ValidatePlan .
    (W02 | W07 . W08 . W04) )
```

Plan powstaje dla określonego celu i aktualnej wersji profilu. Kierunek otrzymuje status potwierdzonego po decyzji użytkownika.

#### R3: PROFILE_MANAGER

R3 odczytuje, tworzy i aktualizuje profil użytkownika oraz kontroluje zgodność zmian. Obsługuje W05–W08, a jej aktywności to `LoadProfile`, `ValidateWrite`, `CommitWrite` i `RejectWrite`. Rola odczytuje dostarczone `UserId`, `ProfileUpdate` i `ExpectedVersion`, zmienia `UserProfile` oraz tworzy `ProfileSnapshot` i `ProfileWriteStatus`.

```text
PROFILE_MANAGER =
  ( W05 . LoadProfile . W06
  | W07 . ValidateWrite .
    (CommitWrite | RejectWrite) . W08 )*
```

Przy odrzuconym zapisie profil pozostaje bez zmian. Każda aktualizacja dotyczy właściwego użytkownika i uwzględnia oczekiwaną wersję profilu.

#### R4: INTEREST_ANALYST

R4 analizuje zainteresowania, motywacje i preferencje, a następnie wskazuje możliwe kierunki rozwoju. Użytkownik podejmuje decyzję o wyborze kierunku. Rola obsługuje M01 i M02, a jej aktywności to `ValidateInterestContext`, `AnalyzePreferences`, `IdentifyPossibleDirections` i `BuildInterestReport`. Odczytuje `InterestContext`, `CareerPreferences` i `Motivations`, a wynikiem jej pracy jest `InterestReport`.

```text
INTEREST_ANALYST =
  ( M01 . ValidateInterestContext .
    [AnalyzePreferences . IdentifyPossibleDirections] .
    BuildInterestReport . M02 )*
```

Przy brakujących danych rola zwraca status `INCOMPLETE`. Kierunek otrzymuje status zatwierdzonego dopiero po decyzji użytkownika.

#### R5: COMPETENCY_ANALYST

R5 analizuje zadeklarowane umiejętności, doświadczenie transferowalne i możliwe luki kompetencyjne. Obsługuje M03 i M04. Jej aktywności to `ValidateCompetencyContext`, `ExtractDeclaredSkills`, `IdentifyTransferableSkills`, `IdentifyGaps` i `BuildCompetencyReport`. Rola odczytuje `ProfessionalExperience`, `DeclaredSkills`, `TargetDirection` i `TargetCompetencyReference`, a wynikiem analizy jest `CompetencyReport`.

```text
COMPETENCY_ANALYST =
  ( M03 . ValidateCompetencyContext .
    [ExtractDeclaredSkills . IdentifyTransferableSkills .
      [IdentifyGaps]] .
    BuildCompetencyReport . M04 )*
```

Analiza luk wymaga określonego celu i odniesienia do wymaganych kompetencji. Raport odróżnia deklaracje użytkownika od kompetencji zweryfikowanych.

#### R6: RECOMMENDATION_PLANNER

R6 przygotowuje ścieżkę rozwoju, roadmapę i rekomendacje na podstawie dostępnych analiz oraz preferowanej formy pomocy. Obsługuje M05 i M06. Jej aktywności to `ValidatePlanningContext`, `SelectFormat`, `GeneratePath`, `PersonalizePlan` i `BuildRecommendationResult`. Rola odczytuje `SelectedDirection`, `InterestReport`, `CompetencyReport`, `LearningPreferences` i `RecommendationFormat`. Wynikiem jej pracy jest `RecommendationResult`.

```text
RECOMMENDATION_PLANNER =
  ( M05 . ValidatePlanningContext .
    [SelectFormat . GeneratePath . PersonalizePlan] .
    BuildRecommendationResult . M06 )*
```

Plan odnosi się do wybranego celu i aktualnej wersji profilu. Konkretne źródła edukacyjne otrzymują status zweryfikowanych po sprawdzeniu ich istnienia i dostępności.

---

## 5. Model interakcji Gaia: rejestr protokołów

Rejestr obejmuje 18 interakcji w trzech grupach. Interakcje ról realizowanych przez tego samego agenta opisują ich współpracę wewnętrzną.

### 5.1. Interakcje zewnętrzne (Z01–Z04)

| ID | Nazwa | Strony | Funkcja |
|---|---|---|---|
| Z01 | `ReceiveUserMessage` | Użytkownik → R1 | Odbiór wypowiedzi lub odpowiedzi użytkownika |
| Z02 | `AskUser` | R1 → Użytkownik | Zadanie pytania doprecyzowującego |
| Z03 | `ShowDirections` | R1 → Użytkownik | Wyświetlenie propozycji kierunków |
| Z04 | `ShowRecommendations` | R1 → Użytkownik | Przedstawienie planu lub rekomendacji |

### 5.2. Interakcje wewnętrzne Agenta 0 (W01–W08)

| ID | Nazwa | Role | Znaczenie |
|---|---|---|---|
| W01 | `ForwardUserMessage` | R1 → R2 | Przekazanie treści rozmowy do koordynatora |
| W02 | `OrderClarification` | R2 → R1 | Polecenie zadania pytania |
| W03 | `OrderDirectionPresentation` | R2 → R1 | Polecenie zaprezentowania kierunków |
| W04 | `OrderRecommendationPresentation` | R2 → R1 | Polecenie przedstawienia rekomendacji |
| W05 | `ProfileQuery` | R2 → R3 | Żądanie odczytu profilu |
| W06 | `ProfileResult` | R3 → R2 | Wynik odczytu profilu |
| W07 | `ProfileWrite` | R2 → R3 | Żądanie utworzenia lub aktualizacji profilu |
| W08 | `ProfileWriteResult` | R3 → R2 | Status zapisu i ewentualnie nowa wersja |

W01–W08 opisują współpracę ról Gaia przypisanych do Agenta 0. W BPMN przepływy te przebiegają między jego wewnętrznymi modułami. Komunikację FIPA przedstawiają przepływy między basenami.

### 5.3. Interakcje międzyagentowe (M01–M06)

| ID | Nazwa | Role / agenci | Wynik |
|---|---|---|---|
| M01 | `InterestRequest` | R2/A0 → R4/A1 | Zlecenie analizy zainteresowań |
| M02 | `InterestResult` | R4/A1 → R2/A0 | `InterestReport` |
| M03 | `CompetencyRequest` | R2/A0 → R5/A2 | Zlecenie analizy kompetencji |
| M04 | `CompetencyResult` | R5/A2 → R2/A0 | `CompetencyReport` |
| M05 | `PlanRequest` | R2/A0 → R6/A3 | Zlecenie przygotowania rekomendacji |
| M06 | `PlanResult` | R6/A3 → R2/A0 | `RecommendationResult` |

### 5.4. Pełne definicje sześciu protokołów międzyagentowych

W modelu interakcji Gaia każdy protokół ma cel, inicjatora, odbiorcę, dane wejściowe i wyjściowe oraz opis przetwarzania. Po mapowaniu na agentów parę żądanie–odpowiedź traktujemy jako jedną konwersację FIPA-Request.

#### M01: `InterestRequest`

| Pole Gaia | Specyfikacja |
|---|---|
| Cel | Uruchomić analizę zainteresowań i preferencji zawodowych. |
| Inicjator | R2 `ANALYSIS_COORDINATOR` / A0. |
| Odbiorca | R4 `INTEREST_ANALYST` / A1. |
| Dane wejściowe | `userId`, `sessionId`, `profileVersion`, `InterestContext` (preferencje, motywacje, ograniczenia, zadeklarowany cel). |
| Dane wyjściowe | Zlecenie przyjęte do oceny lub odmowa/błąd zgodny z protokołem komunikacji. |
| Opis przetwarzania | R2 przekazuje jedynie kontekst potrzebny do analizy. R4 kontroluje kompletność danych, a wynik zwraca oddzielnym M02. |

#### M02: `InterestResult`

| Pole Gaia | Specyfikacja |
|---|---|
| Cel | Udostępnić koordynatorowi wynik analizy zainteresowań. |
| Inicjator | R4 / A1. |
| Odbiorca | R2 / A0. |
| Dane wejściowe | Wynik lokalnej analizy wykonanej w R4, identyfikator pierwotnego zlecenia. |
| Dane wyjściowe | `InterestReport` z polami `status`, `candidateDirections`, `explanations`, `missingFields`, `profileVersion`. |
| Opis przetwarzania | R4 zwraca propozycje kierunków albo status informujący o brakujących danych. Kierunek zatwierdza użytkownik. |

#### M03: `CompetencyRequest`

| Pole Gaia | Specyfikacja |
|---|---|
| Cel | Zlecić analizę deklarowanych kompetencji i ewentualnych luk. |
| Inicjator | R2 / A0. |
| Odbiorca | R5 `COMPETENCY_ANALYST` / A2. |
| Dane wejściowe | `userId`, `profileVersion`, `ProfessionalExperience`, `DeclaredSkills`, opcjonalne `TargetDirection` oraz `TargetCompetencyReference`. |
| Dane wyjściowe | Zlecenie przyjęte do oceny albo odmowa/błąd. |
| Opis przetwarzania | R5 analizuje doświadczenie i kompetencje transferowalne. Luki określa dla wskazanego celu i na podstawie materiału porównawczego. |

#### M04: `CompetencyResult`

| Pole Gaia | Specyfikacja |
|---|---|
| Cel | Przekazać raport kompetencji i potencjalnych luk. |
| Inicjator | R5 / A2. |
| Odbiorca | R2 / A0. |
| Dane wejściowe | Rezultat R5, identyfikator odpowiadanego zlecenia. |
| Dane wyjściowe | `CompetencyReport`: `declaredSkills`, `transferableSkills`, `potentialGaps`, `evidenceLevel`, `missingFields`, `status`, `profileVersion`. |
| Opis przetwarzania | R5 przekazuje ocenę opartą na deklaracjach użytkownika i oznacza ich poziom potwierdzenia. |

#### M05: `PlanRequest`

| Pole Gaia | Specyfikacja |
|---|---|
| Cel | Zlecić utworzenie spersonalizowanej rekomendacji rozwoju. |
| Inicjator | R2 / A0. |
| Odbiorca | R6 `RECOMMENDATION_PLANNER` / A3. |
| Dane wejściowe | `SelectedDirection`, `CompetencyReport`, opcjonalnie `InterestReport`, `LearningPreferences`, `RecommendationFormat`, `profileVersion`. |
| Dane wyjściowe | Zlecenie przygotowania planu lub odmowa z przyczyn jawnie opisanych. |
| Opis przetwarzania | R2 zleca przygotowanie planu po ustaleniu celu. R6 korzysta z dostępnego i aktualnego kontekstu. |

#### M06: `PlanResult`

| Pole Gaia | Specyfikacja |
|---|---|
| Cel | Przekazać wygenerowany plan koordynatorowi. |
| Inicjator | R6 / A3. |
| Odbiorca | R2 / A0. |
| Dane wejściowe | Rezultat pracy planisty, identyfikator zlecenia i wersja profilu. |
| Dane wyjściowe | `RecommendationResult` z `roadmap`, `rationale`, `status`, `missingFields`, `profileVersion` i opcjonalnie zweryfikowanymi źródłami. |
| Opis przetwarzania | R2 weryfikuje zgodność celu i wersji profilu, zleca R3 zapis i dopiero potem uruchamia prezentację przez R1. |

### 5.5. Diagramy modelu interakcji

Diagram zbiorczy pokazuje zależności między rolami, w tym współpracę wewnętrzną Agenta 0 i komunikację między A0 a A1, A2 oraz A3 oraz zestawy protokołów Gaia dla poszczególnych par protokołów

![Gaia: model interakcji ról](assets/gaia-interakcje.png)

![InterestRequest / InterestResult](assets/gaia-zainteresowania+.png)![CompetencyRequest / CompetencyResult](assets/gaia-kompetencje+.png) ![PlanRequest / PlanResult](assets/gaia-rekomendacje+.png)

### 5.6. Kontrakt danych na granicy agentów

Proponowana obudowa komunikatu:

```json
{
  "conversationId": "interest-req-001",
  "userId": "user-123",
  "sessionId": "session-456",
  "profileVersion": 4,
  "payload": {
    "preferences": ["praca analityczna"]
  }
}
```

Przykład pokazuje biznesową treść komunikatu. Pełna wiadomość FIPA ACL obejmuje również elementy kontraktu ACL. `conversationId` służy do korelacji odpowiedzi, a `profileVersion` do kontroli aktualności danych.

### 5.7. Statusy domenowe

| Status | Interpretacja | Przykładowe zachowanie |
|---|---|---|
| `COMPLETED` | Zadanie wykonano i wynik jest dostępny | Worker zwraca raport |
| `INCOMPLETE` | Analiza wymaga dodatkowych danych | R2 może zlecić R1 pytania do użytkownika |
| `FAILED` | Wykonanie zadania zakończyło się niepowodzeniem | Orkiestrator obsługuje błąd |

Status `INCOMPLETE` oznacza, że do uzupełnienia analizy potrzebne są dodatkowe dane. Awarię techniczną opisuje status `FAILED`.

---

## 6. Gaia: modele fazy projektowania

### 6.1. Model agentów

W MVP przewidziano po jednej instancji czterech typów agentów: `OrchestratorAgent`, `InterestAgent`, `CompetencyAgent` i `RecommendationAgent`. Ich role opisuje mapowanie w rozdziale 3.2.

### 6.2. Model usług (Service Model)

Model opisuje usługę, dane wejściowe, dane wyjściowe, warunki wstępne i końcowe.

| Usługa | Wykonawca | Wejście | Wyjście | Przykładowy warunek zakończenia |
|---|---|---|---|---|
| `HandleDialogue` | A0 (R1) | Wiadomość i identyfikator sesji | Dane dla koordynatora lub treść dla użytkownika | Wiadomość obsłużona albo jawnie odrzucona |
| `CoordinateAnalysis` | A0 (R2) | Profil, cel, raporty | Integracja i następne działanie | Wybrano kolejny krok lub zgłoszono brak danych |
| `ManageProfile` | A0 (R3) | Identyfikator użytkownika, odczyt/zapis | Profil, nowa wersja albo odmowa zapisu | Aktualizacja zatwierdzona/odrzucona bez naruszenia spójności |
| `AnalyzeInterests` | A1 (R4) | InterestContext | InterestReport | `COMPLETED` albo `INCOMPLETE` |
| `AnalyzeCompetences` | A2 (R5) | CompetencyContext, opcjonalny cel | CompetencyReport | Raport umiejętności i ewentualnych luk |
| `GenerateRecommendations` | A3 (R6) | Cel, raporty, preferencje | RecommendationResult | Przygotowanie planu albo jawne wykazanie braków |

Model usług uwzględnia warunki wstępne, takie jak aktywna sesja, poprawne żądanie lub wybrany cel. Przedstawia obowiązki poszczególnych agentów bez wskazywania technologii wdrożeniowej.

### 6.3. Model znajomości (Acquaintance Model)

Model znajomości jest grafem skierowanym, który wskazuje, między którymi agentami mogą przepływać wiadomości. Kolejność działań i treść komunikatów opisują pozostałe modele.

Zapis krawędzi:

```text
A0 → A1       A1 → A0
A0 → A2       A2 → A0
A0 → A3       A3 → A0
```

Każdy worker przekazuje wyniki do orkiestratora A0, który koordynuje dalsze działania.

---

## 7. BPMN 2.0: zaprojektowane procesy

### 7.1. Rodzaje diagramów BPMN

W modelu SkillPath głównym opisem procesu jest diagram kolaboracji, pokazujący zadania, zdarzenia, bramki i wymianę wiadomości. Uzupełniają go diagram konwersacji, przedstawiający kanały interakcji bez chronologii, oraz diagram choreografii, który pokazuje kolejność i warianty tych interakcji.

### 7.2. Struktura głównej kolaboracji

| Basen (Pool) | Tory (Lanes) lub proces |
|---|---|
| Użytkownik | Basen zewnętrzny typu *black-box* |
| A0: OrchestratorAgent | R1 DialogueHandler, R2 AnalysisCoordinator, R3 ProfileManager |
| A1: InterestAgent | Analiza zainteresowań |
| A2: CompetencyAgent | Analiza kompetencji |
| A3: RecommendationAgent | Generowanie rekomendacji |

`Sequence Flow` porządkuje działania wewnątrz basenu, również między torami Agenta 0. `Message Flow` łączy baseny. Interakcje W01–W08 opisują współpracę ról realizowanych przez A0.

### 7.3. Diagram kolaboracji BPMN 2.0

Diagram kolaboracji przedstawia pięć basenów (użytkownik oraz A0–A3), trzy tory dla ról Agenta 0, bramki XOR i AND, zdarzenia wiadomości oraz przepływy wiadomości między uczestnikami.

![BPMN 2.0: diagram kolaboracji SkillPath](assets/bpmn.svg)

Basen (Pool) oznacza użytkownika zewnętrznego albo odrębnego agenta. Tory (Lanes) dzielą proces A0 na role R1, R2 i R3. Sequence Flow porządkuje czynności wewnątrz jednego basenu, również między jego torami. Message Flow łączy różne baseny. Proces wykorzystuje też repozytorium profilu (`UserProfile`) jako Data Store oraz raporty zainteresowań i kompetencji, analizę zintegrowaną i rekomendacje jako Data Objects.

### 7.4. Proces główny A0: przebieg

R1 odbiera i sprawdza wiadomość, a R2 rozpoznaje intencję. R3 pobiera lub tworzy profil użytkownika. Bramka XOR rozstrzyga, czy użytkownik zna kierunek rozwoju. Jeśli go poszukuje, A1 i A2 równolegle analizują zainteresowania i kompetencje (AND split/join). Przy znanym celu A2 ocenia kompetencje bez wcześniejszej analizy zainteresowań. R2 integruje raporty i sprawdza kompletność danych.

Gdy brakuje informacji, R1 prosi o ich uzupełnienie. Po otrzymaniu odpowiedzi proces wraca do właściwej analizy. Jeśli dane są kompletne, R1 przedstawia możliwe kierunki, a użytkownik wybiera lub potwierdza cel. R3 zapisuje wybór. R2 sprawdza, czy analiza luk odpowiada temu celowi, i w razie potrzeby ponawia M03/M04. R1 ustala formę wsparcia, jeśli użytkownik nie określił jej wcześniej. Następnie R2 zleca A3 przygotowanie planu (M05), odbiera wynik (M06) i sprawdza jego aktualność. R3 zapisuje rekomendację w profilu, a R1 przedstawia ją użytkownikowi.

### 7.5. Procesy workerów

Każdy worker rozpoczyna od odebrania żądania i sprawdzenia kompletności danych. A1 (`InterestAgent`) analizuje preferencje i możliwe kierunki albo zwraca informację o brakach. A2 (`CompetencyAgent`) ocenia doświadczenie i kompetencje transferowalne, a przy znanym celu może także wskazać luki. A3 (`RecommendationAgent`) sprawdza cel, raporty i preferencje, po czym przygotowuje plan albo zgłasza brakujące dane. Każdy przekazuje wynik do A0.

### 7.6. Message Flows między agentami

| Nadawca → odbiorca | Wiadomość | Gaia |
|---|---|---|
| A0 → A1 | `InterestRequest` | M01 |
| A1 → A0 | `InterestResult` | M02 |
| A0 → A2 | `CompetencyRequest` | M03 |
| A2 → A0 | `CompetencyResult` | M04 |
| A0 → A3 | `PlanRequest` | M05 |
| A3 → A0 | `PlanResult` | M06 |

Dodatkowo zewnętrzny użytkownik wysyła wiadomości/wybory i odbiera pytania, propozycje oraz rekomendacje od A0.

### 7.7. Zasoby BPMN

Model wykorzystuje Data Store `UserProfile` jako trwałe repozytorium stanu oraz Data Objects `IntegratedAnalysis`, `RecommendationResult` i raporty specjalistyczne.

### 7.8. Uzupełniające diagramy choreografii i konwersacji

Diagram konwersacji pokazuje, kto z kim współpracuje, bez określania kolejności, a diagram choreografii przedstawia kolejność wymian między uczestnikami.

Zaproponowane przejście od Gaia do BPMN dla liveness R2:

```mermaid
flowchart LR
    S([Wiadomość użytkownika]) --> P[Odczyt / aktualizacja profilu]
    P --> G{Użytkownik zna kierunek?}
    G -->|Nie| D[Zleć A1 i A2 analizy]
    G -->|Tak| C[Zleć A2 ocenę kompetencji]
    D --> I[Integracja wyników]
    C --> I
    I --> Q{Dane wystarczające?}
    Q -->|Nie| X[Pytanie przez R1] --> P
    Q -->|Tak| W[Prezentacja i potwierdzenie celu]
    W --> K[Sprawdzenie luk dla celu]
    K --> R[Zlecenie A3 przygotowania planu]
    R --> V[Walidacja, zapis i prezentacja]
    V --> E([Zakończenie bieżącego przebiegu])
```

---

## 8. FIPA: projekt komunikacji międzyagentowej

### 8.1. Dlaczego FIPA-Request

Ponieważ A0 zleca konkretne zadania znanym workerom, projekt komunikacji oparto na FIPA Request Interaction Protocol (specyfikacja SC00026).

### 8.2. Trzy konwersacje FIPA

| Role / agenci | Protokoły Gaia | Akcja w `REQUEST` | Rezultat w `INFORM` |
|---|---|---|---|
| R2/A0 ↔ R4/A1 | M01 + M02 | `AssessInterests(InterestContext)` | `InterestReport` |
| R2/A0 ↔ R5/A2 | M03 + M04 | `AssessCompetences(CompetencyContext, TargetDirection?)` | `CompetencyReport` |
| R2/A0 ↔ R6/A3 | M05 + M06 | `GenerateRecommendations(SelectedDirection, Reports, Preferences)` | `RecommendationResult` |

### 8.3. Projektowane akty komunikacyjne

| Akt | Funkcja w SkillPath |
|---|---|
| `REQUEST` | Orkiestrator żąda wykonania działania |
| `AGREE` | Worker potwierdza przyjęcie (w projektowanym wariancie opcjonalne) |
| `REFUSE` | Worker odmawia przyjęcia zlecenia |
| `INFORM` | Worker przekazuje informację o wykonaniu i raport |
| `FAILURE` | Worker informuje o niepowodzeniu działania |
| `NOT_UNDERSTOOD` | Odbiorca nie rozumie żądania |

Typowy przebieg obejmuje sekwencję `REQUEST` → opcjonalnie `AGREE` → `INFORM(result(...))`. Worker zwraca `REFUSE` przy odmowie przyjęcia zlecenia. W razie niepowodzenia wysyła `FAILURE`, poprzedzone opcjonalnym `AGREE`. Niezrozumiałe żądanie sygnalizuje przez `NOT_UNDERSTOOD`.

`INFORM` jest aktem komunikacyjnym FIPA. `InterestResult` i `RecommendationResult` to typy danych domenowych przekazywane w treści wiadomości.

### 8.4. Diagram sekwencji FIPA-Request (wzorzec dla trzech workerów)

```mermaid
sequenceDiagram
    participant A0 as A0 OrchestratorAgent
    participant AX as Ax Worker
    A0->>AX: REQUEST(action, context)
    alt Akceptacja i ukończenie zadania
        AX-->>A0: AGREE (opcjonalne)
        AX-->>A0: INFORM(result(report))
    else Odmowa wykonania
        AX-->>A0: REFUSE(reason)
    else Żądanie niezrozumiałe
        AX-->>A0: NOT_UNDERSTOOD(reason)
    else Błąd podczas wykonania
        AX-->>A0: AGREE (opcjonalne)
        AX-->>A0: FAILURE(reason)
    end
```

Wszystkie trzy pary M01/M02, M03/M04 i M05/M06 wykorzystują ten sam wzorzec. Zmieniają się akcja, odbiorca i typ raportu.

### 8.5. `INCOMPLETE` a `FAILURE`

Jeśli A2 przeprowadzi analizę deklarowanych kompetencji bez określonego celu, może zwrócić `INFORM` z `CompetencyReport.status = INCOMPLETE`, wskazując brak podstaw do określenia luk. `FAILURE` sygnalizuje niepowodzenie wykonania żądanego działania.

### 8.6. Kontrakt wiadomości ACL

W dokumentacji FIPA przewidziano pola:

| Pole | Znaczenie |
|---|---|
| `performative` | Akt, np. `REQUEST` lub `INFORM` |
| `sender`, `receiver` | Nadawca i odbiorca |
| `protocol` | Dla tych wymian: `fipa-request` |
| `conversation-id` | Identyfikator całej konwersacji |
| `reply-with`, `in-reply-to` | Korelacja konkretnych wiadomości i odpowiedzi |
| `ontology` | Proponowana nazwa `skillpath-v1`, wymagająca formalnego określenia |
| `language` | Język treści wymaga ustalenia |
| `content` | Akcja i dane właściwe dla SkillPath |

Mapowanie określa przebieg komunikacji i pola wiadomości. Sposób serializacji, semantyka treści i transport pozostają do zaprojektowania.

---

