#!/usr/bin/env perl
use strict;
use warnings;
use Storable qw(fd_retrieve);

# VEP 116 stores transcript objects in one-megabase gzip/Storable blocks.
# Only their scalar attributes are needed. Read them as plain data.
my ($cache, @contigs) = @ARGV;
for my $contig (@contigs) {
    my $directory = "$cache/$contig";
    next unless -d $directory;
    opendir(my $blocks, $directory) or die "Cannot open $directory: $!";
    for my $block (sort readdir($blocks)) {
        next unless $block =~ /^\d+-\d+\.gz$/;
        my $path = "$directory/$block";
        open(my $input, '-|', 'gzip', '-dc', '--', $path) or die "Cannot open $path: $!";
        my $records = eval { fd_retrieve($input, 0) };
        die "Cannot read RefSeq transcripts in $path: $@" if $@;
        close($input) or die "Cannot decompress $path";
        for my $transcript (@{$records->{$contig}}) {
            next unless ($transcript->{stable_id} // '') =~ /^N[MR]_/;
            print join("\t", $contig, map { $transcript->{$_} // '' }
                       qw(start end _gene_stable_id _gene_hgnc_id)), "\n";
        }
    }
    closedir($blocks);
}
