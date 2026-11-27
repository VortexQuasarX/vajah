#!/usr/bin/env Rscript
# Reads path to input CSV (WHO VA format) as args[1] and prints top-3 InterVA5 causes as JSON.
args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1) {
  stop("Usage: run_interva5.R <input_csv_path>")
}

suppressPackageStartupMessages({
  library(openVA)
  library(jsonlite)
})

input_df <- read.csv(args[1], stringsAsFactors = FALSE)
fit <- codeVA(data = input_df, data.type = "WHO2016", model = "InterVA", version = "5.0", write = FALSE)
csmf <- getTopCOD(fit, n = 3)
cat(toJSON(csmf, auto_unbox = TRUE))
