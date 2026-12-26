work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
printf '@pair/1\nACCGTTTT\n+\nIIIIIIII\n' > r1.fq
printf '@pair/2\nCATAGGGG\n+\nIIIIIIII\n' > r2.fq
cutadapt -a TTTT -A GGGG -o a.fq -p b.fq r1.fq r2.fq
grep -qx ACCG a.fq
grep -qx CATA b.fq
