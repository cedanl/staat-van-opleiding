# =============================================================================
# Ververs de studielasttabel voor de factsheet (factsheet/data/studielast_croho.csv).
#
# Bron: DUO Open Onderwijsdata, dataset "Overzicht Erkenningen ho"
# (overzicht-erkenningen-ho), licentie CC-BY 4.0. We halen de actuele
# resource-URL op via de CKAN-API en maken een compact uittreksel: per
# CROHO-code (ERKENDEOPLEIDINGSCODE = opleiding_actueel_equivalent in 1CHO)
# het niveau, de vorm, de studielast en de geldigheidsperiode van het record.
#
# Draait NIET automatisch bij het renderen: de factsheet moet offline werken.
# Gebruik (vanuit de repo-root):
#   Rscript factsheet/ververs_studielast.R            # downloaden via de API
#   Rscript factsheet/ververs_studielast.R pad.csv    # een al gedownload bestand gebruiken
# =============================================================================
suppressPackageStartupMessages(library(dplyr))
API <- "https://onderwijsdata.duo.nl/api/3/action/package_show?id=overzicht-erkenningen-ho"
args <- commandArgs(trailingOnly = TRUE)
hier <- function() { a <- grep("^--file=", commandArgs(FALSE), value = TRUE); if (length(a)) dirname(normalizePath(sub("^--file=", "", a[1]))) else "factsheet" }
UIT <- file.path(hier(), "data", "studielast_croho.csv")

bron <- if (length(args) && file.exists(args[1])) args[1] else {
  meta <- jsonlite::fromJSON(API)
  res <- meta$result$resources
  url <- res$url[grepl("\\.csv$", res$url, ignore.case = TRUE)][1]
  if (is.na(url)) stop("Geen CSV-resource gevonden in ", API)
  tmp <- tempfile(fileext = ".csv"); message("Download: ", url); utils::download.file(url, tmp, mode = "wb", quiet = TRUE); tmp
}

x <- read.csv(bron, colClasses = "character", check.names = FALSE)
nodig <- c("ERKENDEOPLEIDINGSCODE", "NIVEAU", "VORM", "STUDIELAST", "STUDIELASTEENHEID", "BEGINDATUM_RECORD", "EINDDATUM_RECORD")
stopifnot("Onverwachte kolommen in de DUO-tabel" = all(nodig %in% names(x)))
uit <- x |>
  transmute(code = ERKENDEOPLEIDINGSCODE, niveau = NIVEAU, vorm = tolower(VORM), studielast = as.integer(STUDIELAST),
            eenheid = STUDIELASTEENHEID, begindatum = BEGINDATUM_RECORD, einddatum = EINDDATUM_RECORD) |>
  filter(niveau %in% c("HBO-AD", "HBO-BA", "HBO-MA", "WO-BA", "WO-MA"), !is.na(studielast)) |>
  distinct() |>
  # records met dezelfde studielast samenvoegen tot één periode (open einde = nog geldig)
  mutate(eind_sort = ifelse(einddatum == "", "9999-12-31", einddatum)) |>
  group_by(code, niveau, vorm, studielast, eenheid) |>
  summarise(begindatum = min(begindatum), einddatum = max(eind_sort), .groups = "drop") |>
  mutate(einddatum = ifelse(einddatum == "9999-12-31", "", einddatum)) |>
  arrange(code, vorm, begindatum)
dir.create(dirname(UIT), showWarnings = FALSE, recursive = TRUE)
write.csv(uit, UIT, row.names = FALSE, na = "")
message("Geschreven: ", UIT, " (", nrow(uit), " regels, ", n_distinct(uit$code), " codes)")
