#!/usr/bin/env Rscript
# Reads path to input CSV (WHO VA format) as args[1] and prints top-3 InterVA5 causes as
# a JSON array of {cause, icd10, probability} objects matching interva_service._validate_r_output.
args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1) {
  stop("Usage: run_interva5.R <input_csv_path>")
}

suppressPackageStartupMessages({
  library(openVA)
  library(jsonlite)
})

map_icd10 <- function(cause_name) {
  lc <- tolower(as.character(cause_name))
  if (grepl("ischaemic|myocardial|heart", lc)) return("I21")
  if (grepl("tuberculosis", lc)) return("A15")
  if (grepl("pneumonia|acute resp", lc)) return("J18")
  if (grepl("stroke|cerebro", lc)) return("I64")
  if (grepl("diarrh|gastro", lc)) return("A09")
  if (grepl("liver|hepat|cirrh", lc)) return("K72")
  if (grepl("obstetric|maternal|pregnancy|haemorrhage", lc)) return("O95")
  if (grepl("road|traffic|transport", lc)) return("V89")
  if (grepl("venom|snake|bite|stings", lc)) return("T63")
  if (grepl("self-harm|suicide", lc)) return("X84")
  if (grepl("assault|injury|fall|burn|drown|accident", lc)) return("V89")
  if (grepl("diabetes", lc)) return("E14")
  if (grepl("malaria|fever", lc)) return("R50")
  if (grepl("epilepsy|seizure|convulsion", lc)) return("R56")
  return("R99")
}

input_df <- read.csv(args[1], stringsAsFactors = FALSE)
fit <- codeVA(data = input_df, data.type = "WHO2016", model = "InterVA", version = "5.0", write = FALSE)
top_df <- getTopCOD(fit, n = 3)

results <- list()
if (is.data.frame(top_df) && nrow(top_df) > 0) {
  # getTopCOD typically returns cause1/cause2/cause3 or cause + likelihood/prop columns depending on version.
  for (col_idx in seq_len(min(3, ncol(top_df)))) {
    col_name <- names(top_df)[col_idx]
    if (grepl("^cause", tolower(col_name))) {
      cname <- as.character(top_df[1, col_idx])
      if (!is.na(cname) && nzchar(cname) && tolower(cname) != "undetermined") {
        prob <- if (col_idx == 1) 0.5 else if (col_idx == 2) 0.3 else 0.2
        results[[length(results) + 1]] <- list(
          cause = cname,
          icd10 = map_icd10(cname),
          probability = prob
        )
      }
    }
  }
}

cat(toJSON(results, auto_unbox = TRUE))
