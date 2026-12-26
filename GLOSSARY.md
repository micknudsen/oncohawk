# Oncohawk

Oncohawk analyzes tumor-only whole-genome sequencing data from hematological
cancers. Molecular biologists and clinicians need to be able to read what a
particular release is designed to examine.

## Language

**Tumor-only analysis**:
Analysis of a tumor specimen without a matched normal specimen from the same
person.

**Preset**:
A named selection of reference resources, disease-specific knowledge, or
both, supplied with an Oncohawk release.

**Analysis preset**:
A **preset** that pairs one **reference bundle** with one compatible
**knowledge bundle** for a particular Oncohawk release. Several analysis
presets can share a single **reference bundle**.

**Sample analysis**:
The assessment of one tumor sample under one **analysis preset**.
The same sample can undergo several analyses when the diagnosis is uncertain.

**Sample sheet**:
The list of tumor samples in an analysis run. Each sample appears once
with one or more distinct **analysis presets**.

**Input sheet**:
The list of paired read files for the samples in the **sample sheet**.
Each row identifies one file pair, its sample, **library**, flow cell,
lane, and **adapter trimming** choice.

**Library**:
One physical preparation of DNA from a sample for sequencing. Sequencing
the same preparation on additional lanes or flow cells still yields reads
from the same library. A separate preparation from that sample is a
different library.

**Read group**:
Reads from one **library** that share a sequencing origin, such as a
particular lane on a particular flow cell. Two libraries sequenced on the
same lane have separate read groups.

**Unique molecular identifier (UMI)**:
A short DNA sequence attached to an original molecule during **library**
preparation to help identify reads derived from that molecule.

**Sample index**:
A sequence used to assign reads from pooled **libraries** to their
library of origin during demultiplexing. Illumina libraries can use
one index (i7) or a pair of indexes (i7 and i5).

**Adapter trimming**:
Removal of adapter sequence from the ends of reads that extend beyond
the DNA fragment into the attached adapter.

**Adapter alias**:
A short name for the recommended R1 and R2 sequences used for
**adapter trimming** with a particular library preparation kit.

**Reference preset**:
A **preset** that specifies the exact reference resources and versions
required to prepare a **reference bundle**.

**Reference bundle**:
The prepared set of reference resources that gives a **knowledge bundle** and
a **tumor-only analysis** a common genomic frame of reference.

**Knowledge definition**:
A human-readable description of the regions and alterations of interest for
a disease, such as a particular exon of a named transcript or a recurrent
translocation.

**Knowledge bundle**:
The analysis-ready form of a **knowledge definition** resolved against a
specific **reference bundle**.

**Bundle identity**:
The identifier for a **reference bundle** or **knowledge bundle** determined
by its source data, definitions, and preparation software. Multiple Oncohawk
releases can require the same **bundle identity**.

## Assessing an alteration

**Analysis scope**:
The set of alterations Oncohawk is intended to assess, determined solely by
the **knowledge definition**. Length alone does not exclude an otherwise
qualifying alteration.

**Detection capability**:
The ability of a particular release's methods to detect an alteration under
specified conditions. Inclusion in **analysis scope** alone does not
establish this capability.

**Deletion-insertion (delins)**:
A single alteration that replaces one or more consecutive reference bases
with another sequence, excluding single-base substitutions and inversions.

**Equivalent placements**:
Different positions for the same small insertion or deletion that produce
identical resulting DNA sequences on the same genomic reference.

**Reporting scope**:
The set of findings eligible for reporting under the rules in a
**knowledge definition**.

**Sample-specific assessability**:
Whether the data from a particular sample are adequate to assess a given
alteration within the **analysis scope**.

**Quality-control limitation**:
A finding from a completed assessment that restricts what can be concluded
for a sample, such as insufficient coverage of a targeted exon.

**QC report**:
A summary of data quality and warnings for a sample. It identifies
problems that warrant investigation, such as a **read group** that
contributed no usable reads.

**Technical failure**:
A problem that prevents a required analysis step from completing successfully,
such as a variant caller crashing.
