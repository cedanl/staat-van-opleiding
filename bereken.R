# =============================================================================
# Factsheet opleiding (prototype) — rekenlaag.
#
# R berekent alle getallen, regels en teksten uit het 1CHO-bestand en schrijft
# een data.js; factsheet.html tekent alleen. Het template bevat geen
# opleidingsspecifieke tekst. Geen AI: vaste regels bepalen wat opvalt.
#
# Gebruik (vanuit de repo-root; zie README.md voor staat1cho en STAAT1CHO_DIR):
#   Rscript bereken.R "<opleidingsnaam>" [uit.js] [1cho.csv] [vorm] [Dec_instellingscode.csv]
#
# Bewuste afwijkingen van de package-definities (zie README.md):
#   - cohort = eerstejaars-OPLEIDING (hoofdinschrijving, verblijfsjaar opleiding = 1)
#   - uitval = vaste horizon (niet ingeschreven op 1 oktober van jaar 2 en geen diploma)
#   - rendement waarneembaar als instroomjaar + k <= laatste jaar in de data
#   - switch = zelfde niveau; bachelor -> master is doorstroom
#
# Opbouw: 0) instellingen  1) inlezen  2) type  3) uitkomsten  4) blokken
#         5) regels  6) export
# =============================================================================
suppressPackageStartupMessages({ library(dplyr); library(tidyr) })

hier <- function() {
  a <- grep("^--file=", commandArgs(FALSE), value = TRUE)
  if (length(a)) dirname(normalizePath(sub("^--file=", "", a[1]))) else getwd()
}
FS_DIR <- hier()   # repo-root: de map van dit script
# Het package staat1cho levert categoriseer_vooropleiding() en ONBEKENDE_POSTCODES.
# Beide zijn niet geexporteerd (NAMESPACE), dus gebruiken we staat1cho::: .
STAAT1CHO_DIR <- Sys.getenv("STAAT1CHO_DIR")
if (nzchar(STAAT1CHO_DIR)) {
  suppressMessages(devtools::load_all(STAAT1CHO_DIR, quiet = TRUE))   # lokale clone van cedanl/staat-van-onderwijsinstelling
} else {
  if (!requireNamespace("staat1cho", quietly = TRUE))
    stop("Package staat1cho niet gevonden. Installeer met remotes::install_github(\"cedanl/staat-van-onderwijsinstelling\") ",
         "of zet STAAT1CHO_DIR op een lokale clone.", call. = FALSE)
  suppressMessages(library(staat1cho))
}
categoriseer_vooropleiding <- staat1cho:::categoriseer_vooropleiding
ONBEKENDE_POSTCODES        <- staat1cho:::ONBEKENDE_POSTCODES

args <- commandArgs(trailingOnly = TRUE)
OPLEIDING <- if (length(args) >= 1) args[1] else "B International Business Administration"
UIT       <- if (length(args) >= 2) args[2] else file.path(FS_DIR, "uit", "data.js")
F_1CHO    <- if (length(args) >= 3 && nzchar(args[3])) args[3] else if (nzchar(STAAT1CHO_DIR)) file.path(STAAT1CHO_DIR, "data", "EV299XX24_DEMO_enriched.csv") else
  stop("Geen 1CHO-bestand opgegeven. Geef het pad als derde argument: Rscript bereken.R \"<opleiding>\" uit/data.js pad/naar/1cho.csv ",
       "(of zet STAAT1CHO_DIR op een lokale clone van staat-van-onderwijsinstelling voor het demobestand).", call. = FALSE)
VORM_ARG  <- if (length(args) >= 4 && nzchar(args[4])) args[4] else NA_character_
F_DEC     <- if (length(args) >= 5) args[5] else NA_character_

# ---- 0. instellingen ----------------------------------------------------------
MIN_N        <- 10   # privacy: groepen en cellen kleiner dan dit tonen we niet
MIN_N_REGEL  <- 30   # een regel kijkt alleen naar groepen met minstens zoveel studenten
POOL         <- 3    # gepoold venster: de laatste 3 waarneembare cohorten
# Nominale duur per opleidingstype in jaren.
# TODO studielast uit DUO Overzicht Erkenningen ho: per masteropleiding de echte
# nominale duur (1, 2 of 3 jaar) ophalen. Tot die tijd geldt deze standaard.
MASTER_NOMINAAL_STANDAARD_JAREN <- 3
NOMINAAL_JAREN <- c(ad = 2, hbo_ba = 4, wo_ba = 3, wo_ma = MASTER_NOMINAAL_STANDAARD_JAREN, hbo_ma = MASTER_NOMINAAL_STANDAARD_JAREN)
HOOFD <- "hoofdinschrijving binnen het domein actuele instelling"
ASSETS <- Sys.getenv("NPULS_ASSETS_DIR", file.path(Sys.getenv("USERPROFILE", Sys.getenv("HOME")), ".cache", "ceda", "npuls-assets", "0.3.0"))
IS_DEMO <- grepl("DEMO", basename(F_1CHO), ignore.case = TRUE)

# ---- hulpfuncties -----------------------------------------------------------------
nl  <- function(x, d = 0) formatC(x, format = "f", digits = d, decimal.mark = ",", big.mark = ".")
pct <- function(x) ifelse(is.na(x), "–", paste0(nl(x, 0), "%"))      # één conventie: hele procenten
pp  <- function(x) paste0(nl(abs(x), 0), " procentpunt")
lijst <- function(df) if (is.null(df) || !nrow(df)) list() else lapply(seq_len(nrow(df)), function(k) as.list(df[k, , drop = FALSE]))
opsomming <- function(x) if (length(x) <= 1) x else paste0(paste(head(x, -1), collapse = ", "), " en ", tail(x, 1))
zonder_prefix <- function(x) sub("^(B|M|Ad) ", "", x)
# Wilson-interval (95%) voor een proportie, in procenten
wilson <- function(k, n, z = 1.96) {
  if (is.na(n) || n == 0) return(c(NA, NA))
  p <- k / n; m <- (p + z^2 / (2 * n)) / (1 + z^2 / n); h <- z * sqrt(p * (1 - p) / n + z^2 / (4 * n^2)) / (1 + z^2 / n)
  100 * c(m - h, m + h)
}
# verschil van twee proporties met 95%-BI (normale benadering); in procentpunt
verschil <- function(k1, n1, k2, n2, z = 1.96) {
  if (any(is.na(c(n1, n2))) || n1 == 0 || n2 == 0) return(list(d = NA, lo = NA, hi = NA, zeker = FALSE))
  p1 <- k1 / n1; p2 <- k2 / n2; se <- sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
  d <- 100 * (p1 - p2); h <- 100 * z * se
  list(d = d, lo = d - h, hi = d + h, zeker = (d - h) > 0 | (d + h) < 0)
}
# Privacy voor een verdeling (stapel, 100%-balk): cellen < MIN_N gaan naar "overig".
# Is "overig" daarna zelf 1..MIN_N-1, dan gaat ook de kleinste getoonde cel erbij,
# zodat geen cel uit het totaal af te leiden is (complement).
onderdruk <- function(groep, n, overig = "overig") {
  d <- tibble(groep = as.character(groep), n = as.integer(n)) |> filter(n > 0)
  klein <- d$n < MIN_N
  if (!any(klein)) return(d)
  rest <- sum(d$n[klein]); d <- d[!klein, ]
  while (rest > 0 && rest < MIN_N && nrow(d)) { i <- which.min(d$n); rest <- rest + d$n[i]; d <- d[-i, ] }
  if (rest > 0) d <- bind_rows(d, tibble(groep = overig, n = rest))
  if (sum(d$n) < MIN_N || all(d$groep == overig)) d <- d[0, ]   # alleen "overig" over: niets te tonen
  d
}

# ---- 1. inlezen ---------------------------------------------------------------------
kol <- c("persoonsgebonden_nummer", "inschrijvingsjaar", "opleidingscode", "opleiding_actueel_equivalent",
         "opleidingscode_naam_opleiding", "opleidingsvorm", "opleidingsfase_actueel",
         "type_hoger_onderwijs_binnen_soort_hoger_onderwijs", "soort_hoger_onderwijs",
         "soort_inschrijving_actuele_instelling", "verblijfsjaar_actuele_opleiding_instelling",
         "diplomajaar", "soort_diploma_instelling", "datum_uitschrijving", "datum_tekening_diploma",
         "actuele_instelling", "geslacht", "leeftijd_per_peildatum_1_oktober",
         "indicatie_internationale_student", "indicatie_eer_actueel", "eerste_jaar_in_het_hoger_onderwijs",
         "hoogste_vooropleiding_voor_het_ho_omschrijving_vooropleiding", "gem_eindcijfer_vo_van_de_hoogste_vooropl_voor_het_ho",
         "hoogste_vooropleiding_binnen_het_ho", "instelling_van_de_hoogste_vooropl_binnen_het_ho",
         "postcodecijfers_student_op_1_oktober")
r <- readr::read_delim(F_1CHO, delim = ";", col_types = readr::cols(.default = "c"), col_select = dplyr::all_of(kol),
                       show_col_types = FALSE) |>
  transmute(pnr = persoonsgebonden_nummer, jaar = as.integer(inschrijvingsjaar),
            code = opleiding_actueel_equivalent, ruwe_code = opleidingscode, naam = opleidingscode_naam_opleiding,
            vorm = opleidingsvorm, fase = opleidingsfase_actueel, niveau = type_hoger_onderwijs_binnen_soort_hoger_onderwijs,
            soort = soort_hoger_onderwijs, hoofd = soort_inschrijving_actuele_instelling == HOOFD,
            vj_opl = suppressWarnings(as.integer(verblijfsjaar_actuele_opleiding_instelling)),
            dj = suppressWarnings(as.integer(diplomajaar)), soort_dipl = soort_diploma_instelling,
            d_uit = as.Date(datum_uitschrijving, "%Y%m%d"), inst = actuele_instelling,
            geslacht, leeftijd = suppressWarnings(as.integer(leeftijd_per_peildatum_1_oktober)),
            int = indicatie_internationale_student, eer = indicatie_eer_actueel,
            eerste_ho = suppressWarnings(as.integer(eerste_jaar_in_het_hoger_onderwijs)),
            vo_oms = hoogste_vooropleiding_voor_het_ho_omschrijving_vooropleiding,
            eindcijfer = suppressWarnings(as.numeric(gem_eindcijfer_vo_van_de_hoogste_vooropl_voor_het_ho)) / 10,
            ho_voor = suppressWarnings(as.integer(hoogste_vooropleiding_binnen_het_ho)),
            ho_voor_inst = instelling_van_de_hoogste_vooropl_binnen_het_ho,
            pc4 = suppressWarnings(as.integer(postcodecijfers_student_op_1_oktober)))
L <- max(r$jaar)                                     # laatste studiejaar in de data (peildatum 1 oktober L)
INST_CODE <- names(sort(table(r$inst), decreasing = TRUE))[1]
INST_NAAM <- if (IS_DEMO) paste0("Demo-instelling (", INST_CODE, ")") else {
  nm <- if (!is.na(F_DEC) && file.exists(F_DEC)) { dec <- read.csv2(F_DEC, colClasses = "character"); dec$naam[match(INST_CODE, dec$instellingscode)] } else NA
  if (is.na(nm)) paste0("Instelling ", INST_CODE) else nm }

# ---- 2. type, code, vorm, nominale duur --------------------------------------------
bepaal_type <- function(niv, soort, naam) case_when(
  grepl("associate", niv, ignore.case = TRUE) | grepl("^Ad ", naam) ~ "ad",
  grepl("^bachelor", niv) & grepl("beroeps", soort) ~ "hbo_ba",
  grepl("^bachelor", niv) ~ "wo_ba",
  grepl("^master", niv) & grepl("beroeps", soort) ~ "hbo_ma",
  grepl("^master", niv) ~ "wo_ma",
  TRUE ~ "uitsluiten")
# Studielast uit DUO "Overzicht Erkenningen ho" (data/studielast_croho.csv, zie ververs_studielast.R).
# Per code en vorm het record dat geldig is op 1 september van het cohortjaar
# (begindatum <= datum < einddatum); is er geen geldig record, dan het meest recente.
SL <- read.csv(file.path(FS_DIR, "data", "studielast_croho.csv"), colClasses = "character") |>
  mutate(studielast = as.integer(studielast), begin = as.Date(begindatum), eind = as.Date(ifelse(einddatum == "", "9999-12-31", einddatum)))
NIVEAU_TYPE <- c("HBO-AD" = "ad", "HBO-BA" = "hbo_ba", "WO-BA" = "wo_ba", "HBO-MA" = "hbo_ma", "WO-MA" = "wo_ma")
studielast_op <- function(cd, vrm, jaar) {
  x <- SL[SL$code == cd, ]; if (!nrow(x)) return(NULL)
  if (any(x$vorm == vrm)) x <- x[x$vorm == vrm, ]
  d <- as.Date(paste0(jaar, "-09-01")); g <- x[x$begin <= d & d < x$eind, ]
  if (!nrow(g)) g <- x
  g <- g[order(g$begin, decreasing = TRUE), ][1, ]
  list(ects = g$studielast, jaren = g$studielast / 60, niveau = g$niveau, type = unname(NIVEAU_TYPE[g$niveau]))
}
stopifnot("Opleiding niet gevonden in het 1CHO-bestand" = OPLEIDING %in% r$naam)
# type per code: niveau uit de DUO-tabel als de code daar staat (betere bron), anders uit 1CHO
codes_type <- r |> distinct(code, vorm, niveau, soort, naam) |> group_by(code, vorm) |> slice(1) |> ungroup() |>
  rowwise() |> mutate(sl = list(studielast_op(code, vorm, max(r$jaar))),
                      type = if (!is.null(sl)) sl$type else bepaal_type(niveau, soort, naam),
                      nom_duo = if (!is.null(sl)) sl$jaren else NA_real_) |> ungroup() |> select(code, vorm, type, nom_duo)
r <- r |> select(-any_of("type")) |> left_join(codes_type, by = c("code", "vorm")) |>
  mutate(type = coalesce(type, bepaal_type(niveau, soort, naam)),
         nom = coalesce(nom_duo, unname(NOMINAAL_JAREN[type])),
         laag = if_else(type %in% c("wo_ma", "hbo_ma"), "master", if_else(type == "uitsluiten", "anders", "bachelor")))
eigen <- r |> filter(naam == OPLEIDING)
OPL_CODE <- names(sort(table(eigen$code), decreasing = TRUE))[1]               # opleiding_actueel_equivalent
RUWE_CODES <- sort(unique(r$ruwe_code[r$code == OPL_CODE]))
TYPE <- names(sort(table(r$type[r$code == OPL_CODE]), decreasing = TRUE))[1]
stopifnot("Opleidingstype niet ondersteund" = TYPE != "uitsluiten")
LAAG <- if_else(TYPE %in% c("wo_ma", "hbo_ma"), "master", "bachelor")
IS_MASTER <- LAAG == "master"
TYPE_LABEL <- c(ad = "Associate degree", hbo_ba = "Bachelor (hbo)", wo_ba = "Bachelor (wo)", wo_ma = "Master (wo)", hbo_ma = "Master (hbo)")[[TYPE]]
TYPE_MV <- c(ad = "Ad's", hbo_ba = "hbo-bachelors", wo_ba = "wo-bachelors", wo_ma = "wo-masters", hbo_ma = "hbo-masters")[[TYPE]]

# cohort = eerstejaars-opleiding: hoofdinschrijving, verblijfsjaar opleiding = 1, geen schakelprogramma
maak_cohort <- function(codes) r |>
  filter(code %in% codes, hoofd, vj_opl == 1, fase != "schakelprogramma") |>
  arrange(pnr, code, jaar) |> distinct(pnr, code, .keep_all = TRUE)
coh_alle <- r |> filter(hoofd, vj_opl == 1, fase != "schakelprogramma", type != "uitsluiten") |>
  arrange(pnr, code, jaar) |> distinct(pnr, code, .keep_all = TRUE)
VORMEN <- coh_alle |> filter(code == OPL_CODE) |> count(vorm, sort = TRUE)
VORM <- if (!is.na(VORM_ARG)) VORM_ARG else VORMEN$vorm[1]                      # dominante vorm, of parameter
coh <- coh_alle |> filter(code == OPL_CODE, vorm == VORM)
# nominale duur: DUO-studielast (ECTS / 60) voor deze code en vorm; anders de standaard per type
SLX <- studielast_op(OPL_CODE, VORM, L)
NOM_GEVONDEN <- !is.null(SLX)
NOM_EXACT <- if (NOM_GEVONDEN) SLX$jaren else unname(NOMINAAL_JAREN[TYPE])
NOM <- as.integer(ceiling(NOM_EXACT - 1e-9))         # vensters in hele studiejaren
NOM_TEKST <- if (abs(NOM_EXACT - round(NOM_EXACT)) < 1e-9) paste0(round(NOM_EXACT), " jaar") else paste0(nl(NOM_EXACT, 1), " jaar")
NOM_NOOT <- if (NOM_GEVONDEN) paste0("Nominale duur: ", SLX$ects, " EC = ", NOM_TEKST, " (DUO, Overzicht Erkenningen ho).") else paste0("Nominale duur niet gevonden in de DUO-tabel; aangenomen ", NOM_TEKST, ".")
# rendementsvensters per type (KPI = tweede); de master gebruikt nominaal en nominaal + 1
REND_K <- switch(TYPE, ad = c(2, 3, 4), hbo_ba = c(4, 5, 8), wo_ba = c(3, 4, 5), c(NOM, NOM + 1))
REND_KPI <- if (IS_MASTER) NOM + 1 else REND_K[2]
HERINSCHR <- TYPE %in% c("wo_ba", "hbo_ba")         # UNL/VH: bachelorrendement van herinschrijvers
HORIZON_STATUS <- NOM + 1                            # exclusieve status op nominaal + 1
# vergelijkingsgroep: zelfde type, zelfde nominale duur, zelfde vorm, de opleiding zelf niet
vgl <- coh_alle |> filter(type == TYPE, vorm == VORM, code != OPL_CODE, as.integer(ceiling(nom - 1e-9)) == NOM)
VGL_KORT <- paste0("alle ", TYPE_MV)
VGL_LANG <- paste0("alle ", TYPE_MV, " (", VORM, ") van ", INST_NAAM, ", zonder deze opleiding")
naam_van <- function(cd) { m <- r |> distinct(code, naam) |> group_by(code) |> slice(1); m$naam[match(cd, m$code)] }

# ---- 3. uitkomsten per student -----------------------------------------------------
ins <- r |> distinct(pnr, jaar, code, laag)                                     # alle inschrijvingen bij de instelling
DIPL_TYPES <- unique(r$soort_dipl[grepl("diploma", r$soort_dipl %||% "")])
dipl <- r |> filter(!is.na(dj), dj > 0, grepl("diploma", soort_dipl)) |>
  mutate(dlaag = if_else(grepl("master", soort_dipl), "master", "bachelor")) |>
  group_by(pnr, code, dlaag) |> summarise(dj = min(dj), .groups = "drop")
# status van elke student uit een cohort aan het begin van studiejaar jaar + k (diploma's t/m jaar + k - 1)
status_op <- function(c0, k, eigen_code_kol = "code") {
  c0 <- c0 |> select(pnr, jaar, ecode = all_of(eigen_code_kol), elaag = laag) |> mutate(peil = jaar + k)
  i <- c0 |> inner_join(ins, by = c("pnr", "peil" = "jaar"), relationship = "many-to-many") |>
    group_by(pnr, ecode) |>
    summarise(in_eigen = any(code == ecode), in_zelfde = any(code != ecode & laag == first(elaag)),
              in_ander = any(laag != first(elaag) & laag != "anders"), .groups = "drop")
  d <- c0 |> inner_join(dipl, by = "pnr", relationship = "many-to-many") |> filter(dj <= jaar + k - 1) |>
    group_by(pnr, ecode) |>
    summarise(d_eigen = any(code == ecode & dlaag == first(elaag)), d_elders = any(code != ecode & dlaag == first(elaag)),
              d_ander = any(dlaag != first(elaag)), .groups = "drop")
  c0 |> left_join(i, by = c("pnr", "ecode")) |> left_join(d, by = c("pnr", "ecode")) |>
    mutate(across(c(in_eigen, in_zelfde, in_ander, d_eigen, d_elders, d_ander), ~ coalesce(.x, FALSE)),
           waarneembaar = peil <= L,
           status = case_when(d_eigen ~ "Diploma eigen opleiding", d_elders ~ "Diploma elders (zelfde niveau)",
                              in_eigen ~ "Nog bezig", in_zelfde ~ "Switch", in_ander | d_ander ~ "Ander niveau",
                              TRUE ~ "Uitval"),
           status = factor(status, STATUSSEN)) |>
    select(pnr, jaar, status, waarneembaar)
}
STATUSSEN <- c("Diploma eigen opleiding", "Diploma elders (zelfde niveau)", "Nog bezig", "Switch", "Ander niveau", "Uitval")
verrijk <- function(c0) {
  s1 <- status_op(c0, 1) |> select(pnr, jaar, st1 = status, obs1 = waarneembaar)
  sh <- status_op(c0, HORIZON_STATUS) |> select(pnr, jaar, sth = status, obsh = waarneembaar)
  out <- c0 |> left_join(s1, by = c("pnr", "jaar")) |> left_join(sh, by = c("pnr", "jaar"))
  # diploma zelfde niveau bij de instelling binnen k jaar; waarneembaar als jaar + k <= L
  dz <- c0 |> select(pnr, jaar, laag) |> inner_join(dipl, by = "pnr", relationship = "many-to-many") |>
    filter(dlaag == laag) |> group_by(pnr, jaar) |> summarise(dj_zelfde = min(dj), .groups = "drop")
  de <- c0 |> select(pnr, jaar, code, laag) |> inner_join(dipl, by = c("pnr", "code"), relationship = "many-to-many") |>
    filter(dlaag == laag) |> group_by(pnr, jaar) |> summarise(dj_eigen = min(dj), .groups = "drop")
  out |> left_join(dz, by = c("pnr", "jaar")) |> left_join(de, by = c("pnr", "jaar")) |>
    mutate(uitval1 = st1 == "Uitval", switch1 = st1 == "Switch",
           herinschr = obs1 & st1 %in% c("Nog bezig", "Diploma eigen opleiding"),
           voorop = categoriseer_vooropleiding(vo_oms),
           vo_groep = case_when(voorop %in% c("havo", "vwo") ~ "havo/vwo", voorop == "mbo" ~ "mbo", TRUE ~ "overig"),
           int_lab = if_else(int == "internationale student", "internationaal", "Nederlands"),
           nieuw_ho = case_when(is.na(eerste_ho) ~ "onbekend", eerste_ho == jaar ~ "nieuw in het ho", TRUE ~ "eerder in het ho"))
}
coh <- verrijk(coh); vgl <- verrijk(vgl)
rend <- function(d, k, alleen_herinschr = FALSE) {
  d <- d |> filter(jaar + k <= L); if (alleen_herinschr) d <- d |> filter(herinschr)
  d |> mutate(ok = !is.na(dj_zelfde) & dj_zelfde <= jaar + k - 1)
}
message(OPLEIDING, " | code ", OPL_CODE, " | type ", TYPE, " | vorm ", VORM, " | cohort ", L, ": ", sum(coh$jaar == L))

# ---- cohortreeksen ------------------------------------------------------------------
JAREN <- (L - 11):L
per_cohort <- function(d) {
  base <- tibble(jaar = JAREN)
  u <- d |> filter(obs1) |> group_by(jaar) |> summarise(n_u = n(), k_u = sum(uitval1), k_s = sum(switch1), .groups = "drop")
  uh <- d |> filter(obsh) |> group_by(jaar) |> summarise(n_h = n(), k_h = sum(sth == "Uitval"), .groups = "drop")
  out <- base |> left_join(d |> count(jaar, name = "n"), by = "jaar") |> left_join(u, by = "jaar") |> left_join(uh, by = "jaar")
  for (k in REND_K) {
    x <- rend(d, k) |> group_by(jaar) |> summarise(n = n(), ok = sum(ok), .groups = "drop")
    names(x)[2:3] <- paste0(c("n_r", "k_r"), k); out <- left_join(out, x, by = "jaar")
  }
  if (HERINSCHR) { x <- rend(d, REND_KPI, TRUE) |> group_by(jaar) |> summarise(n_rh = n(), k_rh = sum(ok), .groups = "drop"); out <- left_join(out, x, by = "jaar") }
  out |> mutate(n = coalesce(n, 0L))
}
pc_o <- per_cohort(coh); pc_v <- per_cohort(vgl)
p100 <- function(k, n) ifelse(is.na(n) | n < MIN_N, NA, 100 * k / n)
laatste_obs <- function(pc, nkol) { j <- pc$jaar[!is.na(pc[[nkol]]) & pc[[nkol]] >= MIN_N]; if (length(j)) max(j) else NA }
# één vensterconventie: laatste cohort + gepoold laatste POOL cohorten, altijd met n
venster <- function(kkol, nkol) {
  j <- laatste_obs(pc_o, nkol); if (is.na(j)) return(NULL)
  jj <- (j - POOL + 1):j
  po <- pc_o |> filter(jaar %in% jj); pv <- pc_v |> filter(jaar %in% jj)
  list(jaar = j, van = min(jj), tot = j,
       o = p100(pc_o[[kkol]][pc_o$jaar == j], pc_o[[nkol]][pc_o$jaar == j]), n = pc_o[[nkol]][pc_o$jaar == j],
       o3 = p100(sum(po[[kkol]], na.rm = TRUE), sum(po[[nkol]], na.rm = TRUE)), n3 = sum(po[[nkol]], na.rm = TRUE), k3 = sum(po[[kkol]], na.rm = TRUE),
       v3 = p100(sum(pv[[kkol]], na.rm = TRUE), sum(pv[[nkol]], na.rm = TRUE)), nv3 = sum(pv[[nkol]], na.rm = TRUE), kv3 = sum(pv[[kkol]], na.rm = TRUE))
}
W_UIT  <- if (IS_MASTER) venster("k_h", "n_h") else venster("k_u", "n_u")
W_SW   <- if (IS_MASTER) NULL else venster("k_s", "n_u")
W_REND <- if (HERINSCHR) venster("k_rh", "n_rh") else venster(paste0("k_r", REND_KPI), paste0("n_r", REND_KPI))
W_REND_NOM <- if (IS_MASTER) venster(paste0("k_r", NOM), paste0("n_r", NOM)) else NULL
venster_tekst <- function(w) if (is.null(w)) "" else paste0("cohort ", w$jaar, " (n = ", w$n, "); cohorten ", w$van, "–", w$tot, " samen: ",
                                                         pct(w$o3), " (n = ", nl(w$n3), ")")
UITVAL_LABEL <- if (IS_MASTER) paste0("Gestopt zonder diploma binnen ", HORIZON_STATUS, " jaar") else "Uitval na 1 jaar"
REND_LABEL <- if (HERINSCHR) paste0("Diploma binnen ", REND_KPI, " jaar (herinschrijvers)") else paste0("Diploma binnen ", REND_KPI, " jaar")

# ---- 5. regels (onzekerheidsbewust) --------------------------------------------------
# Een regel vuurt alleen als (a) de groepen groot genoeg zijn (MIN_N_REGEL),
# (b) het effect boven de drempel ligt en (c) het 95%-betrouwbaarheidsinterval
# van het verschil de nul niet bevat. Score = effect / drempel * gewicht.
regel <- function(id, gewicht, f) { r <- tryCatch(f(), error = function(e) NULL); if (is.null(r)) NULL else c(list(id = id, soort = "regel"), r, list(score = r$ratio * gewicht)) }
pool_trend <- function(kkol, nkol) {   # laatste POOL waarneembare cohorten tegen de POOL daarvoor
  j <- laatste_obs(pc_o, nkol); if (is.na(j)) return(NULL)
  a <- pc_o |> filter(jaar %in% (j - POOL + 1):j); b <- pc_o |> filter(jaar %in% (j - 2 * POOL + 1):(j - POOL))
  list(j = j, k1 = sum(a[[kkol]], na.rm = TRUE), n1 = sum(a[[nkol]], na.rm = TRUE), k0 = sum(b[[kkol]], na.rm = TRUE), n0 = sum(b[[nkol]], na.rm = TRUE),
       van = j - 2 * POOL + 1, tot = j)
}
vergelijk_regel <- function(w, drempel, wat_kort, wat) {
  if (is.null(w) || w$n3 < MIN_N_REGEL || w$nv3 < MIN_N_REGEL) return(NULL)
  v <- verschil(w$k3, w$n3, w$kv3, w$nv3); if (abs(v$d) < drempel || !v$zeker) return(NULL)
  list(ratio = abs(v$d) / drempel, kort = paste0(wat_kort, " ", if (v$d > 0) "hoger" else "lager", " dan ", VGL_KORT),
       kop = paste0(wat, " ligt ", pp(v$d), " ", if (v$d > 0) "hoger" else "lager", " dan bij ", VGL_KORT, "."),
       tekst = paste0("Cohorten ", w$van, "–", w$tot, ": ", pct(w$o3), " (n = ", nl(w$n3), ") tegen ", pct(w$v3), " bij ", VGL_KORT,
                      " (n = ", nl(w$nv3), "). Verschil ", nl(abs(v$d)), " procentpunt, 95%-BI ", nl(v$lo), " tot ", nl(v$hi), "."))
}
trend_regel <- function(kkol, nkol, drempel, wat_kort, wat) {
  t <- pool_trend(kkol, nkol); if (is.null(t) || t$n1 < MIN_N_REGEL || t$n0 < MIN_N_REGEL) return(NULL)
  v <- verschil(t$k1, t$n1, t$k0, t$n0); if (abs(v$d) < drempel || !v$zeker) return(NULL)
  list(ratio = abs(v$d) / drempel, kort = paste0(wat_kort, " ", if (v$d > 0) "stijgt" else "daalt"),
       kop = paste0(wat, " is ", if (v$d > 0) "gestegen" else "gedaald", " van ", pct(100 * t$k0 / t$n0), " naar ", pct(100 * t$k1 / t$n1), "."),
       tekst = paste0("Cohorten ", t$tot - POOL + 1, "–", t$tot, ": ", pct(100 * t$k1 / t$n1), " (n = ", nl(t$n1), "), tegen ",
                      pct(100 * t$k0 / t$n0), " in ", t$van, "–", t$tot - POOL, " (n = ", nl(t$n0), "). 95%-BI van het verschil: ",
                      nl(v$lo), " tot ", nl(v$hi), " procentpunt."))
}
n_coh <- function(j) { v <- pc_o$n[pc_o$jaar == j]; if (length(v)) v else 0L }
u_k <- if (IS_MASTER) "k_h" else "k_u"; u_n <- if (IS_MASTER) "n_h" else "n_u"
r_k <- if (HERINSCHR) "k_rh" else paste0("k_r", REND_KPI); r_n <- if (HERINSCHR) "n_rh" else paste0("n_r", REND_KPI)
UITVAL_ZIN <- if (IS_MASTER) paste0("Het aandeel dat zonder diploma stopt binnen ", HORIZON_STATUS, " jaar") else "De uitval na 1 jaar"
regels <- list(
  regel("uitval_vgl", 1.0, function() vergelijk_regel(W_UIT, 5, "Uitval", UITVAL_ZIN)),
  regel("uitval_trend", 1.2, function() trend_regel(u_k, u_n, 5, "Uitval", UITVAL_ZIN)),
  regel("rend_vgl", 1.0, function() vergelijk_regel(W_REND, 5, "Rendement", paste0("Het aandeel met een diploma binnen ", REND_KPI, " jaar"))),
  regel("rend_trend", 0.9, function() trend_regel(r_k, r_n, 5, "Rendement", paste0("Het aandeel met een diploma binnen ", REND_KPI, " jaar"))),
  regel("switch_vgl", 0.7, function() if (IS_MASTER) NULL else vergelijk_regel(W_SW, 3, "Switch", "De switch binnen 1 jaar")),
  regel("instroom", 0.8, function() {
    n1 <- n_coh(L); n0 <- mean(vapply((L - 3):(L - 1), n_coh, 0L)); if (n1 < MIN_N_REGEL || n0 < MIN_N_REGEL) return(NULL)
    ch <- 100 * (n1 - n0) / n0; if (abs(ch) < 20) return(NULL)
    list(ratio = abs(ch) / 20, kort = paste0("Instroom ", if (ch > 0) "groeit" else "krimpt"),
         kop = paste0("De instroom ", if (ch > 0) "groeit" else "krimpt", " naar ", n1, " studenten."),
         tekst = paste0("In ", L, " begonnen ", n1, " studenten, tegen gemiddeld ", nl(n0), " in ", L - 3, "–", L - 1, " (",
                        if (ch > 0) "+" else "−", pct(abs(ch)), ")."))
  }))
# kansengelijkheid-regel volgt na de groepenberekening (zie blok groepen)

# ---- 4. blokken ------------------------------------------------------------------------
reeks <- function(kkol, nkol, pc = pc_o) lapply(JAREN, function(j) { x <- pc[pc$jaar == j, ]
  list(jaar = j, v = p100(x[[kkol]], x[[nkol]]), n = x[[nkol]]) })

# -- cover: kerncijfers
kc <- function(id, label, w, venster_label) if (is.null(w)) list(id = id, label = label, leeg = TRUE, sub = "nog niet waarneembaar") else
  list(id = id, label = label, sub = paste0("cohort ", w$jaar, " · n = ", w$n), waarde = pct(w$o), o = w$o,
       o3 = w$o3, v3 = w$v3, n3 = w$n3, nv3 = w$nv3, venster = paste0(w$van, "–", w$tot))
inst_n <- vapply(JAREN, n_coh, 0L)
kerncijfers <- c(
  list(list(id = "instroom", label = "Instroom", sub = paste0("eerstejaars opleiding ", L), waarde = nl(n_coh(L)),
            gem3 = mean(vapply((L - 3):(L - 1), n_coh, 0L)), spark = lijst(tibble(jaar = JAREN, n = inst_n)))),
  if (IS_MASTER) list(kc("rend_nom", paste0("Diploma binnen ", NOM, " jaar"), W_REND_NOM)) else list(kc("uitval", UITVAL_LABEL, W_UIT)),
  list(kc("rend", REND_LABEL, W_REND)),
  if (IS_MASTER) list(kc("uitval", UITVAL_LABEL, W_UIT)) else list(kc("switch", "Switch binnen 1 jaar", W_SW)))

trend <- list(
  uitval = list(label = UITVAL_LABEL, opl = reeks(u_k, u_n), vgl = reeks(u_k, u_n, pc_v)),
  rend = list(label = REND_LABEL, opl = reeks(r_k, r_n), vgl = reeks(r_k, r_n, pc_v)),
  noot = paste0("Per instroomcohort; punten met minder dan ", MIN_N, " studenten tonen we niet. ",
                if (IS_MASTER) paste0("Gestopt = niet meer ingeschreven bij de instelling ", HORIZON_STATUS, " jaar na instroom en geen diploma. ")
                else "Uitval = niet ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma (vaste horizon). ",
                if (HERINSCHR) paste0("Rendement: herinschrijvers (in jaar 2 nog in deze opleiding), diploma van de instelling op hetzelfde niveau binnen ", REND_KPI, " jaar. ")
                else paste0("Rendement: diploma van de instelling op hetzelfde niveau binnen ", REND_KPI, " jaar. ")))
trend_kop <- {
  t <- pool_trend(u_k, u_n)
  if (is.null(t) || t$n0 < MIN_N || t$n1 < MIN_N) paste0(UITVAL_LABEL, " en rendement per cohort") else {
    v <- verschil(t$k1, t$n1, t$k0, t$n0)
    if (!v$zeker || abs(v$d) < 3) paste0(sub("^(\\w)", "\\U\\1", tolower(UITVAL_LABEL), perl = TRUE), " is stabiel over de cohorten")
    else paste0(UITVAL_LABEL, " ", if (v$d > 0) "stijgt" else "daalt", ": ", pct(100 * t$k0 / t$n0), " → ", pct(100 * t$k1 / t$n1)) }
}

# -- instroom: volume (master: naar herkomst), samenstelling (laatste 5 vs vorige 5), herkomst provincie
herkomst_master <- function(d) {
  # eigen bachelor: bachelordiploma van deze instelling vóór de masterstart. De aansluitende
  # bachelor is die met dezelfde naam, anders de bachelor die de meeste studenten levert.
  bd <- d |> select(pnr, jaar) |> inner_join(dipl |> filter(dlaag == "bachelor"), by = "pnr", relationship = "many-to-many") |>
    filter(dj <= jaar) |> group_by(pnr, jaar) |> slice_max(dj, n = 1, with_ties = FALSE) |> ungroup() |> select(pnr, jaar, bcode = code)
  d <- d |> left_join(bd, by = c("pnr", "jaar"))
  bnaam <- naam_van(d$bcode)
  zelfde <- paste0("B ", zonder_prefix(OPLEIDING))
  aansl <- if (zelfde %in% r$naam) zelfde else { t <- sort(table(bnaam), decreasing = TRUE); if (length(t)) names(t)[1] else NA }
  d |> mutate(bnaam = bnaam, herkomst = case_when(
    !is.na(bnaam) & bnaam == aansl ~ paste0("eigen bachelor (", zonder_prefix(aansl), ")"),
    !is.na(bnaam) ~ "andere bachelor van de instelling",
    # geen bachelordiploma in de inschrijvingen, wel volgens 1CHO: hoogste vooropleiding binnen het ho bij deze instelling
    ho_voor_inst == INST_CODE & ho_voor %/% 100 %in% c(8, 9) ~ "andere bachelor van de instelling",
    ho_voor %/% 100 %in% c(9, 11, 7, 12, 13) ~ "andere wo-instelling",
    ho_voor %/% 100 %in% c(6, 8, 10) ~ "hbo",
    grepl("buitenlands", tolower(vo_oms)) ~ "buitenland",
    TRUE ~ "overig of onbekend"))
}
if (IS_MASTER) coh <- herkomst_master(coh)
vol <- coh |> filter(jaar %in% JAREN)
volume <- if (IS_MASTER) {
  lv <- c(unique(grep("^eigen bachelor", vol$herkomst, value = TRUE)), "andere bachelor van de instelling", "andere wo-instelling", "hbo", "buitenland", "overig of onbekend")
  lapply(JAREN, function(j) { x <- vol |> filter(jaar == j)
    o <- x |> count(herkomst) |> (\(t) onderdruk(t$herkomst, t$n))()
    list(jaar = j, n = nrow(x), delen = lijst(o |> mutate(groep = factor(groep, c(lv, "overig"))) |> arrange(groep) |> mutate(groep = as.character(groep)))) })
} else lapply(JAREN, function(j) list(jaar = j, n = sum(vol$jaar == j), delen = list()))
herk_lv <- if (IS_MASTER) c(unique(grep("^eigen bachelor", coh$herkomst, value = TRUE)), "andere bachelor van de instelling", "andere wo-instelling", "hbo", "buitenland", "overig of onbekend", "overig") else character()
med_leeftijd <- round(median(vgl$leeftijd[vgl$jaar %in% (L - 4):L], na.rm = TRUE))
leeftijd_klasse <- function(x) as.character(cut(x, c(-Inf, med_leeftijd - 0.5, med_leeftijd + 0.5, med_leeftijd + 1.5, Inf),
  labels = c(paste0(med_leeftijd - 1, " of jonger"), med_leeftijd, med_leeftijd + 1, paste0(med_leeftijd + 2, " of ouder"))))
DIMS <- Filter(Negate(is.null), list(
  if (!IS_MASTER) list(naam = "Vooropleiding", f = function(d) as.character(d$voorop), orde = c("havo", "vwo", "mbo", "ho", "buitenlands", "overig", "onbekend")),
  list(naam = "Geslacht", f = function(d) d$geslacht, orde = c("vrouw", "man")),
  list(naam = "Leeftijd", f = function(d) leeftijd_klasse(d$leeftijd), orde = c(paste0(med_leeftijd - 1, " of jonger"), med_leeftijd, med_leeftijd + 1, paste0(med_leeftijd + 2, " of ouder"))),
  list(naam = "Herkomst", f = function(d) d$int_lab, orde = c("Nederlands", "internationaal")),
  if (!IS_MASTER) list(naam = "Ervaring in het ho", f = function(d) d$nieuw_ho, orde = c("nieuw in het ho", "eerder in het ho", "onbekend")),
  if (IS_MASTER) list(naam = "Vorige opleiding", f = function(d) if_else(grepl("^eigen bachelor|andere bachelor van de instelling", d$herkomst), "bachelor bij deze instelling", "elders of onbekend"),
                      orde = c("bachelor bij deze instelling", "elders of onbekend"))))
P_NU <- (L - 4):L; P_VOOR <- (L - 9):(L - 5)
samenstelling <- lapply(DIMS, function(dm) {
  x <- coh |> filter(jaar %in% c(P_NU, P_VOOR)); x$groep <- dm$f(x); x$periode <- if_else(x$jaar %in% P_NU, "nu", "voor")
  t <- x |> count(periode, groep)
  nu <- onderdruk(t$groep[t$periode == "nu"], t$n[t$periode == "nu"]); vo <- onderdruk(t$groep[t$periode == "voor"], t$n[t$periode == "voor"])
  g <- intersect(c(dm$orde, "overig"), union(nu$groep, vo$groep))
  list(naam = dm$naam, groepen = lijst(tibble(groep = g, nu = nu$n[match(g, nu$groep)], voor = vo$n[match(g, vo$groep)])))
})
sv <- bind_rows(lapply(samenstelling, function(s) bind_rows(lapply(s$groepen, as_tibble)) |> mutate(dim = s$naam))) |>
  filter(!is.na(nu), !is.na(voor), groep != "overig") |> group_by(dim) |> mutate(a1 = 100 * nu / sum(nu), a0 = 100 * voor / sum(voor)) |> ungroup() |>
  mutate(d = a1 - a0) |> arrange(desc(abs(d)))
groei <- function(p) sum(p$n[p$jaar %in% P_NU], na.rm = TRUE) / max(1, sum(p$n[p$jaar %in% P_VOOR], na.rm = TRUE)) * 100 - 100
pc_tegels <- tribble(~van, ~prov, 1000, "Noord-Holland", 1300, "Flevoland", 1380, "Noord-Holland", 1390, "Utrecht", 1400, "Noord-Holland",
  2200, "Zuid-Holland", 3400, "Utrecht", 4000, "Gelderland", 4200, "Zuid-Holland", 4300, "Zeeland", 4600, "Noord-Brabant", 5300, "Gelderland",
  5400, "Noord-Brabant", 5800, "Limburg", 6500, "Gelderland", 7400, "Overijssel", 7700, "Drenthe", 8000, "Overijssel", 8200, "Flevoland",
  8400, "Friesland", 9300, "Drenthe", 9500, "Groningen", 10000, NA_character_)
tegels <- tribble(~prov, ~afk, ~x, ~y, "Groningen", "GR", 4, 1, "Friesland", "FR", 3, 1, "Noord-Holland", "NH", 2, 2, "Flevoland", "FL", 3, 2,
  "Drenthe", "DR", 4, 2, "Zuid-Holland", "ZH", 2, 3, "Utrecht", "UT", 3, 3, "Overijssel", "OV", 4, 3, "Zeeland", "ZE", 1, 4,
  "Noord-Brabant", "NB", 2, 4, "Gelderland", "GE", 3, 4, "Limburg", "LI", 3, 5)
pcx <- coh$pc4[coh$jaar %in% P_NU]; pcx[pcx %in% as.integer(ONBEKENDE_POSTCODES) | pcx < 1000] <- NA
prov <- pc_tegels$prov[findInterval(pcx, pc_tegels$van)]
pt <- table(prov[!is.na(prov)]); n_nl <- sum(pt)
herk <- tegels |> mutate(n = as.integer(ifelse(is.na(pt[prov]), 0, pt[prov])), aandeel = if (n_nl) 100 * n / n_nl else 0, zichtbaar = n >= MIN_N)
# complement: is er precies één verborgen provincie met studenten, dan is die af te leiden uit n_nl; we tonen n_nl dan niet
n_verborgen <- sum(herk$n > 0 & !herk$zichtbaar)
top_p <- herk |> filter(zichtbaar) |> arrange(desc(n))
pag_instroom <- list(
  kop = paste0(sum(coh$jaar %in% P_NU), " eerstejaars in ", min(P_NU), "–", L, ": ", if (groei(pc_o) >= 0) "+" else "−", pct(abs(groei(pc_o))),
               " tegen de vijf jaar ervoor; bij ", VGL_KORT, " ", if (groei(pc_v) >= 0) "+" else "−", pct(abs(groei(pc_v)))),
  volume = volume, herkomst_lv = herk_lv, master = IS_MASTER,
  volume_kop = if (IS_MASTER) { x <- coh |> filter(jaar %in% P_NU); e <- mean(grepl("^eigen bachelor|andere bachelor van de instelling", x$herkomst))
    paste0(pct(100 * e), " van de masterstudenten deed de bachelor bij deze instelling") } else paste0("Instroom per cohort: ", n_coh(L), " in ", L),
  samenstelling = samenstelling, p_nu = paste0(min(P_NU), "–", L), p_voor = paste0(min(P_VOOR), "–", max(P_VOOR)),
  samenstelling_kop = if (nrow(sv) && abs(sv$d[1]) >= 5) paste0("Aandeel ", sv$groep[1], " (", tolower(sv$dim[1]), ") ", if (sv$d[1] > 0) "steeg" else "daalde",
                                                                 " van ", pct(sv$a0[1]), " naar ", pct(sv$a1[1])) else "De samenstelling van de instroom is stabiel",
  tegels = lijst(select(herk, prov, afk, x, y, n, aandeel, zichtbaar)),
  herkomst_kop = if (nrow(top_p) && top_p$aandeel[1] >= 50) paste0(pct(top_p$aandeel[1]), " woont in ", top_p$prov[1])
                 else if (nrow(top_p)) paste0("De meeste studenten wonen in ", top_p$prov[1]) else "Te weinig studenten per provincie",
  noot_volume = paste0("Eerstejaars van de opleiding (hoofdinschrijving, ", VORM, ", geen schakelprogramma). ",
                       if (IS_MASTER) "Herkomst: bachelordiploma van de instelling uit de inschrijvingen; anders de hoogste vooropleiding binnen het ho. Groepen onder 10 vallen onder overig. " else "",
                       if (nrow(VORMEN) > 1) paste0("Andere vormen (alle cohorten): ", paste(paste0(VORMEN$vorm[VORMEN$vorm != VORM], " ", VORMEN$n[VORMEN$vorm != VORM]), collapse = ", "), "; die tellen hier niet mee.") else paste0("Alle eerstejaars zijn ", VORM, ".")),
  noot_samenstelling = paste0("Aantal eerstejaars per groep in ", min(P_NU), "–", L, " tegen ", min(P_VOOR), "–", max(P_VOOR),
                              ". Groepen onder ", MIN_N, " vallen onder overig."),
  noot_herkomst = paste0("Woonplaats van eerstejaars ", min(P_NU), "–", L, " met een Nederlandse postcode",
                         if (n_verborgen == 1) "" else paste0(" (n = ", nl(n_nl), ")"), ". Provincie benaderd uit de postcode."))

# -- eerste jaar (alleen Ad en bachelor)
if (!IS_MASTER) {
  j1 <- coh |> filter(obs1, jaar %in% (W_UIT$van):(W_UIT$tot))
  route <- lapply(c("havo", "vwo", "mbo", "overig"), function(g) {
    x <- j1 |> mutate(vg = case_when(voorop %in% c("havo", "vwo", "mbo") ~ as.character(voorop), TRUE ~ "overig")) |> filter(vg == g)
    if (nrow(x) < MIN_N) return(list(groep = g, n = nrow(x), toon = FALSE, delen = list()))
    t <- x |> mutate(u = case_when(st1 %in% c("Nog bezig", "Diploma eigen opleiding") ~ "Doorgaan", st1 == "Switch" ~ "Switch",
                                   st1 == "Uitval" ~ "Uitval", TRUE ~ "Ander niveau of elders")) |> count(u)
    o <- onderdruk(t$u, t$n)
    if (!nrow(o)) return(list(groep = g, n = nrow(x), toon = FALSE, delen = list()))
    list(groep = g, n = nrow(x), toon = TRUE, delen = lijst(o |> mutate(aandeel = 100 * n / sum(n))))
  })
  uitv <- j1 |> filter(uitval1) |>                  # d_uit = uitschrijfdatum van de eerstejaarsinschrijving zelf
    mutate(voor_feb = !is.na(d_uit) & d_uit < as.Date(paste0(jaar + 1, "-02-01")))
  vf <- if (nrow(uitv) >= MIN_N) 100 * mean(uitv$voor_feb) else NA
  pag_eerste <- list(
    kop = if (is.null(W_UIT)) "Uitval na 1 jaar nog niet waarneembaar" else paste0(pct(W_UIT$o3), " stopt in het eerste jaar; ", pct(W_UIT$v3), " bij ", VGL_KORT),
    uitval = list(opl = reeks("k_u", "n_u"), vgl = reeks("k_u", "n_u", pc_v), venster = venster_tekst(W_UIT)),
    switch = list(opl = reeks("k_s", "n_u"), vgl = reeks("k_s", "n_u", pc_v), venster = venster_tekst(W_SW),
                  kop = if (is.null(W_SW)) "Switch nog niet waarneembaar" else paste0(pct(W_SW$o3), " switcht binnen 1 jaar naar een andere ", LAAG, "; ", pct(W_SW$v3), " bij ", VGL_KORT)),
    route = route, route_kop = { z <- Filter(function(x) x$toon, route)
      if (length(z) < 2) "Uitkomst na 1 jaar per vooropleiding" else {
        u <- vapply(z, function(x) { d <- Filter(function(q) q$groep == "Uitval", x$delen); if (length(d)) d[[1]]$aandeel else NA }, 0)
        i <- which.max(u); paste0("Studenten met ", z[[i]]$groep, " vallen het vaakst uit (", pct(u[i]), ")") } },
    voor_feb = vf, n_uitv = nrow(uitv),
    feb_kop = if (is.na(vf)) "Te weinig uitvallers om te tonen" else paste0(pct(vf), " van de uitvallers schreef zich al vóór 1 februari uit"),
    noot_uitval = paste0("Uitval = niet ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma (vaste horizon). Stippellijn: ", VGL_LANG, "."),
    noot_switch = "Switch = op 1 oktober van jaar 2 ingeschreven bij een andere opleiding van hetzelfde niveau, niet meer bij deze. Noemer = alle eerstejaars van waarneembare cohorten.",
    noot_route = paste0("Uitkomst op 1 oktober van jaar 2, cohorten ", W_UIT$van, "–", W_UIT$tot, ". Doorgaan = nog in deze opleiding of al diploma. Cellen onder ", MIN_N, " vallen onder overig."),
    noot_feb = paste0("Uitvallers uit cohorten ", W_UIT$van, "–", W_UIT$tot, " (n = ", nrow(uitv), "). Uitschrijven per 31 augustus betekent: niet opnieuw ingeschreven. Alleen een uitschrijving vóór 1 februari zegt iets over vroeg stoppen."))
} else pag_eerste <- NULL

# -- studiesucces
st_c <- tail(sort(unique(coh$jaar[coh$obsh])), 10)
status <- lapply(st_c, function(j) { x <- coh |> filter(jaar == j, obsh) |> count(sth); o <- onderdruk(x$sth, x$n)
  list(jaar = j, n = sum(x$n), delen = lijst(o |> mutate(aandeel = 100 * n / sum(n)))) })
st_pool <- coh |> filter(obsh, jaar %in% tail(st_c, POOL))
st_vgl  <- vgl |> filter(obsh, jaar %in% tail(st_c, POOL))
aand <- function(d, s) if (nrow(d)) 100 * mean(d$sth == s) else NA
rend_trend <- lapply(REND_K, function(k) list(k = k, opl = reeks(paste0("k_r", k), paste0("n_r", k)), vgl = reeks(paste0("k_r", k), paste0("n_r", k), pc_v)))
duur_c <- (L - NOM - 2 - 4):(L - NOM - 2)                       # cohorten waarvan je nominaal + 2 jaar kunt zien
duur <- coh |> filter(jaar %in% duur_c, !is.na(dj_eigen)) |> mutate(jr = dj_eigen - jaar + 1) |> filter(jr >= 1)
duur_t <- tibble(jr = seq_len(NOM + 2)) |> left_join(duur |> mutate(jr = pmin(jr, NOM + 2L)) |> count(jr), by = "jr") |>
  mutate(n = coalesce(n, 0L), label = ifelse(jr == NOM + 2, paste0(jr, "+"), as.character(jr)), nominaal = jr <= NOM)
duur_t <- duur_t |> mutate(aandeel = if (sum(n)) 100 * n / sum(n) else 0, toon = n >= MIN_N)
# complement: is precies één staaf verborgen, verberg dan ook de kleinste getoonde
if (sum(!duur_t$toon & duur_t$n > 0) == 1) { i <- which(duur_t$toon)[which.min(duur_t$n[duur_t$toon])]; duur_t$toon[i] <- FALSE }
binnen_nom <- if (nrow(duur)) 100 * mean(duur$jr <= NOM) else NA
door <- if (!IS_MASTER) {
  dd <- function(d) {
    g <- d |> filter(!is.na(dj_eigen), dj_eigen + 1 <= L)
    m <- g |> select(pnr, jaar, dj_eigen) |> inner_join(ins |> filter(laag == "master") |> rename(mjaar = jaar, mcode = code), by = "pnr", relationship = "many-to-many") |>
      filter(mjaar >= dj_eigen) |> group_by(pnr, jaar) |> slice_min(mjaar, n = 1, with_ties = FALSE) |> ungroup()
    list(n = nrow(g), direct = sum(m$mjaar <= m$dj_eigen + 1), ooit = nrow(m), naar = m |> filter(mjaar <= dj_eigen + 1) |> count(naam = naam_van(mcode), sort = TRUE))
  }
  o <- dd(coh); v <- dd(vgl)
  if (o$n < MIN_N) list(leeg = "Te weinig gediplomeerden om doorstroom te tonen.") else {
    top <- o$naar |> filter(n >= MIN_N, !is.na(naam)); rest <- o$direct - sum(top$n)
    if (rest > 0 && rest < MIN_N && nrow(top)) { top <- top[-nrow(top), ]; rest <- o$direct - sum(top$n) }
    list(kop = paste0(pct(100 * o$direct / o$n), " van de gediplomeerden begint binnen 1 jaar aan een master bij de instelling"),
         direct = 100 * o$direct / o$n, ooit = 100 * o$ooit / o$n, n = o$n, vgl = if (v$n >= MIN_N) 100 * v$direct / v$n else NA,
         lijst = lijst(mutate(top, naam = zonder_prefix(naam))), rest = rest,
         noot = paste0("Eerstejaars van deze opleiding met het bachelordiploma (alle cohorten, n = ", nl(o$n), "). Direct = masterinschrijving bij de instelling uiterlijk het studiejaar na het diploma; ooit: ",
                       pct(100 * o$ooit / o$n), ". Masters onder ", MIN_N, " vallen onder andere."))
  }
} else NULL
pag_succes <- list(
  kop = if (!nrow(st_pool)) "Studiesucces nog niet waarneembaar" else
    paste0(HORIZON_STATUS, " jaar na instroom heeft ", pct(aand(st_pool, "Diploma eigen opleiding")), " een diploma van deze opleiding; ",
           pct(aand(st_vgl, "Diploma eigen opleiding")), " bij ", VGL_KORT),
  horizon = HORIZON_STATUS, statussen = STATUSSEN, status = status,
  pool = { po <- st_pool |> count(sth) |> (\(t) onderdruk(t$sth, t$n))(); pv <- st_vgl |> count(sth) |> (\(t) onderdruk(t$sth, t$n))()
    rows <- intersect(c(STATUSSEN, "overig"), union(po$groep, pv$groep))
    lijst(tibble(s = rows, o = 100 * po$n[match(rows, po$groep)] / sum(po$n), v = 100 * pv$n[match(rows, pv$groep)] / sum(pv$n))) },
  pool_venster = if (length(st_c)) paste0(min(tail(st_c, POOL)), "–", max(st_c)) else "",
  rend = rend_trend, rend_kop = { w <- W_REND; if (is.null(w)) "Rendement nog niet waarneembaar" else paste0(REND_LABEL, ": ", pct(w$o3), " in cohorten ", w$van, "–", w$tot, "; ", pct(w$v3), " bij ", VGL_KORT) },
  duur = lijst(duur_t), duur_kop = if (nrow(duur) < MIN_N) "Te weinig afgestudeerden voor de studieduur" else paste0(pct(binnen_nom), " van de afgestudeerden haalt het diploma binnen ", NOM, " jaar"),
  duur_leeg = nrow(duur) < MIN_N, nominaal = NOM, door = door,
  noot_status = paste0("Situatie ", HORIZON_STATUS, " jaar na instroom (nominaal + 1), per cohort. Elke student telt één keer, in deze volgorde: diploma eigen opleiding, diploma elders op hetzelfde niveau, nog bezig, switch (zelfde niveau), ander niveau, uitval. Cellen onder ", MIN_N, " vallen onder overig."),
  noot_rend = paste0("Diploma van de instelling op hetzelfde niveau binnen k jaar, alle eerstejaars; een cohort telt als instroomjaar + k niet na ", L, " ligt."),
  noot_duur = paste0("Van de afgestudeerden in de eigen opleiding uit cohorten ", min(duur_c), "–", max(duur_c), " (n = ", nrow(duur), "): studiejaren tot het diploma. ", NOM_NOOT))

# -- groepen: kenmerken en kansengelijkheid (gepoold, met 95%-BI)
POOL_G <- if (is.null(W_UIT)) integer() else (W_UIT$van):(W_UIT$tot)
POOL_G5 <- if (!is.null(W_UIT)) (W_UIT$tot - 4):W_UIT$tot else integer()   # vijf cohorten voor de groepen: meer n, smallere BI
gx <- coh |> filter(jaar %in% POOL_G5, if (IS_MASTER) obsh else obs1) |> mutate(uit = if (IS_MASTER) sth == "Uitval" else uitval1)
gem_g <- if (nrow(gx)) 100 * mean(gx$uit) else NA
CONTRAST <- list("Vorige opleiding" = c("elders of onbekend", "bachelor bij deze instelling"), Vooropleiding = c("mbo", "havo/vwo"), Geslacht = c("man", "vrouw"), Herkomst = c("internationaal", "Nederlands"),
                 Leeftijd = c("ouder", "jonger"), "Ervaring in het ho" = c("eerder in het ho", "nieuw in het ho"))
groepen <- lapply(DIMS, function(dm) {
  x <- gx; x$groep <- dm$f(x)
  t <- x |> group_by(groep) |> summarise(n = n(), k = sum(uit), .groups = "drop") |>
    mutate(toon = n >= MIN_N, uitval = ifelse(toon, 100 * k / n, NA), aandeel = 100 * n / sum(n))
  t <- t |> rowwise() |> mutate(lo = if (toon) wilson(k, n)[1] else NA, hi = if (toon) wilson(k, n)[2] else NA) |> ungroup()
  t <- t |> filter(groep != "onbekend") |> arrange(match(groep, dm$orde))
  # vast contrast
  cg <- CONTRAST[[dm$naam]]
  x$c <- switch(dm$naam, Vooropleiding = x$vo_groep, Leeftijd = if_else(x$leeftijd > med_leeftijd, "ouder", "jonger"), x$groep)
  a <- x |> filter(c == cg[1]); b <- x |> filter(c == cg[2])
  v <- if (nrow(a) >= MIN_N && nrow(b) >= MIN_N) verschil(sum(a$uit), nrow(a), sum(b$uit), nrow(b)) else NULL
  lab <- switch(dm$naam, "Vorige opleiding" = "elders tegen eigen bachelor", Vooropleiding = "mbo tegen havo/vwo", Geslacht = "mannen tegen vrouwen", Herkomst = "internationaal tegen Nederlands",
                Leeftijd = paste0("ouder dan ", med_leeftijd, " tegen ", med_leeftijd, " of jonger"), "Ervaring in het ho" = "eerder in het ho tegen nieuw")
  list(naam = dm$naam, groepen = lijst(select(t, groep, n, uitval, lo, hi, toon, aandeel)),
       contrast = list(label = lab, d = v$d %||% NA, lo = v$lo %||% NA, hi = v$hi %||% NA, zeker = v$zeker %||% FALSE,
                       na = nrow(a), nb = nrow(b)))
})
cz <- Filter(function(g) !is.na(g$contrast$d), groepen)
groot <- if (length(cz)) cz[[which.max(vapply(cz, function(g) abs(g$contrast$d), 0))]] else NULL
pag_groepen <- list(
  kop = if (is.null(groot)) "Te weinig studenten om groepen te vergelijken"
        else if (!groot$contrast$zeker || abs(groot$contrast$d) < 5) "Geen duidelijke verschillen in uitval tussen groepen"
        else paste0("Grootste verschil: ", groot$contrast$label, ", ", pp(groot$contrast$d), " ", if (groot$contrast$d > 0) "meer" else "minder", " uitval"),
  groepen = groepen, gem = gem_g, venster = if (length(POOL_G5)) paste0(min(POOL_G5), "–", max(POOL_G5)) else "",
  wat = if (IS_MASTER) paste0("gestopt zonder diploma binnen ", HORIZON_STATUS, " jaar") else "uitval na 1 jaar",
  noot = paste0("Cohorten ", min(POOL_G5), "–", max(POOL_G5), " samen (n = ", nl(nrow(gx)), "). Stip = ", if (IS_MASTER) "gestopt zonder diploma" else "uitval na 1 jaar",
                ", lijn = 95%-betrouwbaarheidsinterval; streep = gemiddelde ", pct(gem_g), ". Verschil: vaste vergelijking per kenmerk, met 95%-BI; ",
                "een verschil telt als het interval de nul niet raakt. Groepen onder ", MIN_N, " tonen we niet."))
regels <- c(regels, list(regel("groep_kloof", 1.0, function() {
  if (is.null(groot) || !groot$contrast$zeker || abs(groot$contrast$d) < 10 || min(groot$contrast$na, groot$contrast$nb) < MIN_N_REGEL) return(NULL)
  g <- groot$contrast
  list(ratio = abs(g$d) / 10, kort = paste0("Verschil bij ", tolower(groot$naam)),
       kop = paste0("Verschil in uitval: ", g$label, " ", pp(g$d), "."),
       tekst = paste0(g$label, ": ", pp(g$d), " ", if (g$d > 0) "meer" else "minder", " uitval (95%-BI ", nl(g$lo), " tot ", nl(g$hi),
                      "; n = ", g$na, " en ", g$nb, ", cohorten ", min(POOL_G5), "–", max(POOL_G5), ")."))
})))

uitkomsten <- Filter(Negate(is.null), lapply(regels, identity))
uitkomsten <- uitkomsten[order(-vapply(uitkomsten, `[[`, 0, "score"))]
gevuurd <- vapply(uitkomsten, `[[`, "", "id")
ctx <- function(w, wat) if (is.null(w)) NULL else list(id = "ctx", soort = "context", kort = "Ter vergelijking",
  tekst = paste0(wat, ", cohorten ", w$van, "–", w$tot, ": ", pct(w$o3), " (n = ", nl(w$n3), "), bij ", VGL_KORT, " ", pct(w$v3),
                 ". Dat verschil is ", { v <- verschil(w$k3, w$n3, w$kv3, w$nv3); if (is.na(v$d)) "niet te bepalen" else if (v$zeker) "klein" else "niet zeker" }, "."))
context <- Filter(Negate(is.null), list(if (!"uitval_vgl" %in% gevuurd) ctx(W_UIT, UITVAL_LABEL), if (!"rend_vgl" %in% gevuurd) ctx(W_REND, REND_LABEL)))
opvallend <- head(c(uitkomsten, context), 3)
lead <- if (length(uitkomsten)) uitkomsten[[1]]$kop else paste0("Geen zekere uitschieters: de opleiding verschilt niet duidelijk van ", VGL_KORT, ".")
message("regels: ", paste(sprintf("%s (%.2f)", gevuurd, vapply(uitkomsten, `[[`, 0, "score")), collapse = ", "))

# -- bijlage: kengetallen per cohort
tab_j <- tail(JAREN, 10)
tab <- function(pc) lijst(tibble(jaar = tab_j) |> left_join(pc, by = "jaar") |>
  transmute(jaar, n = ifelse(n < MIN_N, NA, n),
            uitval = p100(.data[[u_k]], .data[[u_n]]), switch = if (IS_MASTER) NA else p100(k_s, n_u),
            r1 = p100(.data[[paste0("k_r", REND_K[1])]], .data[[paste0("n_r", REND_K[1])]]),
            r2 = p100(.data[[paste0("k_r", REND_K[2])]], .data[[paste0("n_r", REND_K[2])]]),
            r3 = if (length(REND_K) > 2) p100(.data[[paste0("k_r", REND_K[3])]], .data[[paste0("n_r", REND_K[3])]]) else NA,
            rh = if (HERINSCHR) p100(k_rh, n_rh) else NA))
kolommen <- Filter(Negate(is.null), list(list(k = "n", t = "Eerstejaars", e = "n"), list(k = "uitval", t = if (IS_MASTER) paste0("Gestopt ", HORIZON_STATUS, " jr") else "Uitval 1 jr", e = "%"),
  if (!IS_MASTER) list(k = "switch", t = "Switch 1 jr", e = "%"),
  list(k = "r1", t = paste0("Diploma ", REND_K[1], " jr"), e = "%"), list(k = "r2", t = paste0("Diploma ", REND_K[2], " jr"), e = "%"),
  if (length(REND_K) > 2) list(k = "r3", t = paste0("Diploma ", REND_K[3], " jr"), e = "%"),
  if (HERINSCHR) list(k = "rh", t = paste0("Herinschr. ", REND_KPI, " jr"), e = "%")))
pag_bijlage <- list(opl = tab(pc_o), vgl = tab(pc_v), kolommen = kolommen,
  regels = list(
    list(id = "uitval_vgl", r = "Uitval wijkt af", d = paste0(UITVAL_LABEL, ", laatste 3 cohorten samen, tegen ", VGL_KORT), drempel = "5 pp", gewicht = "1,0"),
    list(id = "uitval_trend", r = "Uitval verandert", d = "laatste 3 cohorten samen tegen de 3 daarvoor", drempel = "5 pp", gewicht = "1,2"),
    list(id = "rend_vgl", r = "Rendement wijkt af", d = paste0(REND_LABEL, ", laatste 3 cohorten, tegen ", VGL_KORT), drempel = "5 pp", gewicht = "1,0"),
    list(id = "rend_trend", r = "Rendement verandert", d = "laatste 3 cohorten tegen de 3 daarvoor", drempel = "5 pp", gewicht = "0,9"),
    list(id = "switch_vgl", r = "Switch wijkt af", d = paste0("switch binnen 1 jaar (zelfde niveau) tegen ", VGL_KORT), drempel = "3 pp", gewicht = "0,7"),
    list(id = "instroom", r = "Instroom verandert", d = "laatste cohort tegen het gemiddelde van de 3 daarvoor", drempel = "20%", gewicht = "0,8"),
    list(id = "groep_kloof", r = "Verschil tussen groepen", d = "grootste vaste vergelijking op de groepenpagina", drempel = "10 pp", gewicht = "1,0")),
  gevuurd = as.list(gevuurd))

# ---- 6. export -------------------------------------------------------------------------
D <- list(
  meta = list(opleiding = zonder_prefix(OPLEIDING), type = TYPE, type_label = TYPE_LABEL, master = IS_MASTER, vorm = VORM,
              croho = OPL_CODE, croho_extra = setdiff(RUWE_CODES, OPL_CODE), instelling = INST_NAAM, demo = IS_DEMO,
              vgl_kort = VGL_KORT, vgl_lang = VGL_LANG, min_n = MIN_N, min_n_regel = MIN_N_REGEL, peildatum = paste0("1 oktober ", L),
              bron = "1CijferHO", nominaal = NOM, nominaal_tekst = NOM_TEKST, nominaal_gevonden = NOM_GEVONDEN, nominaal_noot = NOM_NOOT, horizon = HORIZON_STATUS, uitval_label = UITVAL_LABEL, rend_label = REND_LABEL,
              assets = paste0("file:///", gsub("\\\\", "/", normalizePath(ASSETS, mustWork = FALSE)), "/")),
  lead = lead, opvallend = opvallend, kerncijfers = kerncijfers, trend = trend, trend_kop = trend_kop,
  instroom = pag_instroom, eerste = pag_eerste, succes = pag_succes, groepen = pag_groepen, bijlage = pag_bijlage,
  definities = list(
    list(t = "Cohort", d = "eerstejaars van de opleiding: hoofdinschrijving, eerste jaar in deze opleiding bij de instelling, geen schakelprogramma."),
    list(t = if (IS_MASTER) "Gestopt" else "Uitval", d = if (IS_MASTER) paste0("niet meer ingeschreven bij de instelling ", HORIZON_STATUS, " jaar na instroom en geen diploma.") else "niet ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma."),
    if (!IS_MASTER) list(t = "Switch", d = "op 1 oktober van jaar 2 bij een andere opleiding van hetzelfde niveau, niet meer bij deze."),
    list(t = "Rendement", d = paste0("diploma van de instelling op hetzelfde niveau binnen k jaar; waarneembaar als instroomjaar + k niet na ", L, " ligt.")),
    if (HERINSCHR) list(t = "Herinschrijver", d = "in jaar 2 nog ingeschreven bij deze opleiding (of al diploma)."),
    if (!IS_MASTER) list(t = "Doorstroom", d = "na het bachelordiploma naar een master; telt niet als switch."),
    list(t = "Vergelijking", d = paste0(VGL_LANG, ".")),
    list(t = "Venster", d = paste0("laatste waarneembare cohort, plus de laatste ", POOL, " cohorten samen; altijd met n.")),
    list(t = "Privacy", d = paste0("groepen en cellen onder ", MIN_N, " tonen we niet; als één cel uit het totaal af te leiden is, voegen we hem samen.")),
    list(t = "Nominaal", d = NOM_NOOT)))
D$definities <- Filter(Negate(is.null), D$definities)
dir.create(dirname(UIT), showWarnings = FALSE, recursive = TRUE)
writeLines(paste0("window.D = ", jsonlite::toJSON(D, auto_unbox = TRUE, na = "null", null = "null", digits = 6, pretty = TRUE), ";"), UIT, useBytes = TRUE)
message("Geschreven: ", UIT)
