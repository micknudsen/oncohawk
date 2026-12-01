# Independently transcribed 2026-11-29. Gene symbols were selected from the
# original sources before resolving identifiers against HGNC's approved records.
# ELN (2022), Table 4: the two gene mutation groups. https://doi.org/10.1182/blood.2022016867
# IPSS-M (Bernard et al., 2022), Table 1: 16 main-effect genes plus 15 residual
# genes named in its footnote. SF3B1 contributes two features and one gene.
# https://doi.org/10.1056/EVIDoa2200008
# Danish rationale: ALG Myelodysplastisk syndrom - diagnostik og behandling v2.1,
# Prognosticering, IPSS-M section. Danish NGS panels should include all 31 genes
# as a minimum for the most accurate prognosis.
# https://www.dmcg.dk/siteassets/kliniske-retningslinjer---skabeloner-og-vejledninger/kliniske-retningslinjer-opdelt-pa-dmcg/alg/alg_mds_v2.1_admgodk020224.pdf
# HGNC complete approved set, SHA-256 46b83736ec351f15e22331575dce2f08416c5233765b26a08c65e6b42e56b651
# https://storage.googleapis.com/public-download-files/hgnc/tsv/tsv/hgnc_complete_set.txt
# MLL is a previous HGNC symbol for KMT2A (HGNC:7132).
#
# Named findings in these sources:
# AML FLT3 ITD and TKD. AML CEBPA in-frame bZIP, whether monoallelic or biallelic.
# MDS FLT3 ITD or TKD (the Danish guideline particularly highlights ITD).
# MDS KMT2A partial tandem duplication (MLL-PTD, KMT2A-PTD).
# MDS TP53 monoallelic versus multihit (the model variable uses multihit).
# MDS SF3B1 subgroups include isolated del(5q) and the alpha co-mutation context.

EXPECTED_GROUPS = {
    "eln_diagnostic_actionable": {
        "ASXL1": "HGNC:18318",
        "BCOR": "HGNC:20893",
        "CEBPA": "HGNC:1833",
        "DDX41": "HGNC:18674",
        "EZH2": "HGNC:3527",
        "FLT3": "HGNC:3765",
        "IDH1": "HGNC:5382",
        "IDH2": "HGNC:5383",
        "NPM1": "HGNC:7910",
        "RUNX1": "HGNC:10471",
        "SF3B1": "HGNC:10768",
        "SRSF2": "HGNC:10783",
        "STAG2": "HGNC:11355",
        "TP53": "HGNC:11998",
        "U2AF1": "HGNC:12453",
        "ZRSR2": "HGNC:23019",
    },
    "eln_additional": {
        "ANKRD26": "HGNC:29186",
        "BCORL1": "HGNC:25657",
        "BRAF": "HGNC:1097",
        "CBL": "HGNC:1541",
        "CSF3R": "HGNC:2439",
        "DNMT3A": "HGNC:2978",
        "ETV6": "HGNC:3495",
        "GATA2": "HGNC:4171",
        "JAK2": "HGNC:6192",
        "KIT": "HGNC:6342",
        "KRAS": "HGNC:6407",
        "NF1": "HGNC:7765",
        "NRAS": "HGNC:7989",
        "PHF6": "HGNC:18145",
        "PPM1D": "HGNC:9277",
        "PTPN11": "HGNC:9644",
        "RAD21": "HGNC:9811",
        "SETBP1": "HGNC:15573",
        "TET2": "HGNC:25941",
        "WT1": "HGNC:12796",
    },
    "ipss_m": {
        "ASXL1": "HGNC:18318",
        "BCOR": "HGNC:20893",
        "BCORL1": "HGNC:25657",
        "CBL": "HGNC:1541",
        "CEBPA": "HGNC:1833",
        "DNMT3A": "HGNC:2978",
        "ETNK1": "HGNC:24649",
        "ETV6": "HGNC:3495",
        "EZH2": "HGNC:3527",
        "FLT3": "HGNC:3765",
        "GATA2": "HGNC:4171",
        "GNB1": "HGNC:4396",
        "IDH1": "HGNC:5382",
        "IDH2": "HGNC:5383",
        "KMT2A": "HGNC:7132",
        "KRAS": "HGNC:6407",
        "NF1": "HGNC:7765",
        "NPM1": "HGNC:7910",
        "NRAS": "HGNC:7989",
        "PHF6": "HGNC:18145",
        "PPM1D": "HGNC:9277",
        "PRPF8": "HGNC:17340",
        "PTPN11": "HGNC:9644",
        "RUNX1": "HGNC:10471",
        "SETBP1": "HGNC:15573",
        "SF3B1": "HGNC:10768",
        "SRSF2": "HGNC:10783",
        "STAG2": "HGNC:11355",
        "TP53": "HGNC:11998",
        "U2AF1": "HGNC:12453",
        "WT1": "HGNC:12796",
    },
}
