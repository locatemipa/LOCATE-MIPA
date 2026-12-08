# LOCATE MIPA - Analisis statistik pendukung
# Jalankan setelah mengekspor data agregat dari MySQL ke CSV.
data <- read.csv("laporan_agregat.csv", stringsAsFactors = FALSE)
cat("Ringkasan data laporan LOCATE MIPA\n")
print(summary(data))
if ("status_laporan" %in% names(data)) {
  frekuensi <- as.data.frame(table(data$status_laporan))
  names(frekuensi) <- c("Status", "Jumlah")
  print(frekuensi)
  barplot(frekuensi$Jumlah, names.arg=frekuensi$Status,
          main="Jumlah Laporan Berdasarkan Status",
          xlab="Status laporan", ylab="Jumlah laporan",
          col="steelblue", las=2)
}
