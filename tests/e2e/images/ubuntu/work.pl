use strict;
use warnings;
use IO::Socket::INET;

my $server = IO::Socket::INET->new(Listen => 4, LocalAddr => 'localhost', LocalPort => 7000) or die "no server: $@\n";
for my $me (1 .. 4) {
    next if fork;
    my $line = IO::Socket::INET->new(PeerAddr => 'localhost', PeerPort => 7000) or die "no way for $me: $@\n";
    print $line "I am $me\n";
    print scalar <$line>;
    exit;
}
for (1 .. 4) {
    my $client = $server->accept;
    my $said = <$client>;
    print $client "heard: $said";
}
my $well = 1;
while (wait > 0) { $well &&= $? == 0 }
exit !$well;
