# PNG per pagina van een factsheet-PDF, plus een controle op paginatelling en lettertypen.
# Gebruik: Rscript factsheet/preview.R <factsheet.pdf> <uitmap> [dpi]
args <- commandArgs(trailingOnly = TRUE)
f <- args[1]; uit <- args[2]; dpi <- if (length(args) >= 3) as.numeric(args[3]) else 110
dir.create(uit, showWarnings = FALSE, recursive = TRUE)
i <- pdftools::pdf_info(f); fn <- unique(pdftools::pdf_fonts(f)$name)
slug <- sub("^factsheet_", "", tools::file_path_sans_ext(basename(f)))
cat(basename(f), ":", i$pages, "pagina's | lettertypen:", paste(fn, collapse = ", "), "\n")
invisible(pdftools::pdf_convert(f, dpi = dpi, filenames = file.path(uit, sprintf("%s_p%02d.png", slug, seq_len(i$pages))), verbose = FALSE))
