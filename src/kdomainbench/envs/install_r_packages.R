# Install the R packages kdomainbench needs into your own R.
# Only missing packages are installed, from CRAN and Bioconductor as usual.
# Usage: kdomainbench install r, or kdomainbench install metrics. They run
#   Rscript install_r_packages.R [--metrics] [library]
#   (default)  the packages of the six R methods (R >= 4.4)
#   --metrics  the packages of the metric code instead (R >= 4.5 with Bioconductor >= 3.22,
#              the first release with spARI)
#   library    optional separate library. Then set KDB_R_LIB to it.
# The versions of the benchmark are listed in envs/kdb_r.lock.csv of the repository (for reference).
args <- commandArgs(trailingOnly = TRUE)
metrics <- "--metrics" %in% args
args <- setdiff(args, "--metrics")
minimum_r <- if (metrics) "4.5" else "4.4"
if (getRversion() < minimum_r)              # before a long install that could only fail
  stop("this R is ", getRversion(), " (", R.home("bin"), "), and the packages need R >= ", minimum_r,
       ". Name another Rscript in ", if (metrics) "KDB_METRICS_RSCRIPT" else "KDB_RSCRIPT")
if (length(args) > 0) {
  # A separate library is all the R methods see with KDB_R_LIB (plus base R), so a package
  # that is only in your user or site library counts as missing here.
  lib <- args[1]
  dir.create(lib, recursive = TRUE, showWarnings = FALSE)
  .libPaths(lib, include.site = FALSE)
} else {
  lib <- .libPaths()[1]
  if (file.access(lib, 2) != 0) {
    # e.g. an R from a module, whose first library is the read-only system one
    lib <- Sys.getenv("R_LIBS_USER")
    dir.create(lib, recursive = TRUE, showWarnings = FALSE)
    .libPaths(c(lib, .libPaths()))
  }
}
cat("R library:", lib, "\n")
if (is.null(getOption("repos")) || getOption("repos")["CRAN"] %in% c("@CRAN@", NA))
  options(repos = c(CRAN = "https://cloud.r-project.org"))

if (metrics) {
  # what src/kdomainbench/metric_scripts/metrics.R calls. HDF5Array and rhdf5 are behind
  # zellkonverter's reader = "R". The GitHub packages are pinned to the commits of the paper.
  cran <- c("clevr", "aricode", "ClusterR", "BiocManager")
  bioc <- c("spARI", "zellkonverter", "SummarizedExperiment", "HDF5Array", "rhdf5")
  github <- c(lisi = "immunogenomics/lisi@a917556310d8d2c66833dcc35aa3d0f4d1b6e0f4",
              SPARK = "xzhoulab/SPARK@a8b4bf27b804604dfda53da42992f100b8e4e727",
              SpatialPCA = "shangll123/SpatialPCA@1d4dbb1fe6f23b77bb7ed805ce2de8bbc017ef66")
  archive <- character()
} else {
  # what the method scripts load, and mclust, which SC.MEB 1.1 depends on
  cran <- c("PRECAST", "DR.SC", "Seurat", "Rcpp", "RcppArmadillo", "flexclust",
            "philentropy", "fastcluster", "dynamicTreeCut", "purrr", "deldir", "glue", "ggplot2",
            "mclust", "BiocManager")
  bioc <- c("BayesSpace", "zellkonverter", "SingleCellExperiment", "SummarizedExperiment", "scran",
            "scater", "scuttle", "BiocSingular")
  # iSC.MEB is no longer on CRAN. This commit of its authors' repository is its release 1.0.
  github <- c(iSC.MEB = "XiaoZhangryy/iSC.MEB@233471ca6a96e2b5ada79f150d3574c1cd906e15")
  # SC.MEB was archived on CRAN. 1.1 is its last release.
  archive <- c(SC.MEB = "https://cran.r-project.org/src/contrib/Archive/SC.MEB/SC.MEB_1.1.tar.gz")
}
absent <- function(packages) packages[!vapply(packages, requireNamespace, logical(1), quietly = TRUE)]

if (getOption("Ncpus", 1L) == 1L) options(Ncpus = min(4L, parallel::detectCores()))   # build 4 packages at a time
todo <- absent("BiocManager")
if (length(todo)) install.packages(todo, lib = lib)
# CRAN and this R's Bioconductor release as one source. DR.SC and PRECAST are on CRAN and need
# Bioconductor packages, so the two cannot be installed one after the other. And from here on,
# dependencies come from this release, never a newer one.
options(repos = BiocManager::repositories())
todo <- absent(c(cran, bioc))
build_logs <- tempfile("kdb_build_")        # one <package>.out per package built, read again below
dir.create(build_logs)
if (length(todo)) install.packages(todo, lib = lib, keep_outputs = build_logs)
# lisi, SPARK and SC.MEB ask for C++11, which RcppArmadillo >= 15.4 no longer compiles under:
# build them as C++14. R_MAKEVARS_USER replaces ~/.R/Makevars, so its lines are kept.
user_makevars <- Sys.getenv("R_MAKEVARS_USER", "~/.R/Makevars")
makevars <- tempfile("Makevars")
writeLines(c(if (file.exists(user_makevars)) readLines(user_makevars), "CXX11STD = -std=gnu++14"), makevars)
Sys.setenv(R_MAKEVARS_USER = makevars)
# The GitHub packages come as the archive of their commit, not through the GitHub API, which
# limits requests per address and rejects an outdated token in GITHUB_PAT. remotes would ask
# the API again for the "Remotes:" line of SpatialPCA, so the packages are installed without it:
# what a package needs from CRAN and Bioconductor first, then the package itself. A repository
# is built first (R CMD build), which leaves out files a release does not hold, such as the
# compiled Windows objects in src/ of iSC.MEB.
options(timeout = max(600, getOption("timeout")))   # the repositories are tens of MB, the default is 60 s
install_source <- function(url, build = FALSE) {
  file <- tempfile(fileext = ".tar.gz")
  download.file(url, file, mode = "wb", quiet = TRUE)
  folder <- tempfile("kdb_source_")
  untar(file, exdir = folder)
  package_dir <- list.dirs(folder, recursive = FALSE)[1]
  fields <- read.dcf(file.path(package_dir, "DESCRIPTION"), fields = c("Depends", "Imports", "LinkingTo"))
  needs <- trimws(sub("[(].*", "", unlist(strsplit(fields[!is.na(fields)], ","))))
  needs <- absent(setdiff(needs, c("R", rownames(installed.packages(priority = "base")))))
  if (length(needs)) install.packages(needs, lib = lib, keep_outputs = build_logs)
  if (build) {
    here <- setwd(folder)
    on.exit(setwd(here))
    built <- system2(file.path(R.home("bin"), "R"), c("CMD", "build", "--no-build-vignettes", "--no-manual",
                                                      shQuote(basename(package_dir))))
    if (built != 0) stop("R CMD build failed for ", basename(package_dir), ", its output is above")
    package_dir <- list.files(folder, pattern = "[.]tar[.]gz$", full.names = TRUE)[1]
  }
  install.packages(package_dir, lib = lib, repos = NULL, type = "source")
}
github_archive <- function(repository_at_commit)
  sub("^(.*)@(.*)$", "https://github.com/\\1/archive/\\2.tar.gz", repository_at_commit)
for (package in absent(names(github))) install_source(github_archive(github[[package]]), build = TRUE)
for (package in absent(names(archive))) install_source(archive[[package]])

still_absent <- absent(c(cran, bioc, names(github), names(archive)))
for (package in intersect(still_absent, rownames(installed.packages())))
  message(package, " is installed but does not load: ",
          tryCatch({loadNamespace(package); ""}, error = conditionMessage))
if ("spARI" %in% still_absent)
  message("spARI is in Bioconductor from release 3.22 (R 4.5). This R uses release ", BiocManager::version())
# The lines of the build output that name a missing system library or header, which are
# otherwise far up the screen. Packages that failed only because one they need failed have none,
# and neither have the GitHub and archive packages: R keeps no output of a local file, and
# theirs is the last on the screen.
reasons <- character()
installed <- rownames(installed.packages())
for (log in list.files(build_logs, pattern = "[.]out$", full.names = TRUE)) {
  package <- sub("[.]out$", "", basename(log))
  if (package %in% installed) next
  lines <- grep("fatal error:|configure: error:|Configuration failed|^ *\\* (deb|rpm):", readLines(log, warn = FALSE),
                value = TRUE)
  if (length(lines)) reasons <- c(reasons, paste0("  ", package, ": ", trimws(unique(lines))))
}
if (length(reasons))
  message("\nPackages that did not build, with the reason from their build output. A missing header (.h) ",
          "or library is installed with the system's package manager (apt, dnf) or loaded as a module:\n",
          paste(reasons, collapse = "\n"), "\n")
if (length(still_absent)) stop("not installed: ", paste(still_absent, collapse = ", "))
cat("all R packages of the kdomainbench", if (metrics) "metrics" else "methods", "are installed\n")
