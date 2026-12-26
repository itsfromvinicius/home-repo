#!/bin/bash
cd "$(dirname "$0")/.."; D=$PWD/ensaio
rm -rf $D/vez ~/.local/share/ensaio-facebook $D/janela $D/*.png $D/acessos.log; cp -r scripts/robo_facebook/janela $D/janela
sed -i 's#share/robo-facebook#share/ensaio-facebook#; s#}/robo-facebook$#}/ensaio-facebook#; s#=robo-facebook-#=ensaio-facebook-#; s/TELA=:97/TELA=:96/; s/PORTA=4541/PORTA=4551/; s/PUB=8474/PUB=8479/; s/DEPURAR=9237/DEPURAR=9247/' $D/janela/login.sh
sed -i 's#^OPCOES=(#&--test-type "--host-resolver-rules=MAP * 127.0.0.1:4552" --ignore-certificate-errors --disable-quic #' $D/janela/chrome.sh
sed -i "s#^GUARDAR = .*#GUARDAR = ('python3', '$D/guarda_falsa.py')#" $D/janela/roteiro.py
sed -i "s#^CASA_DO_GUARDAR = .*#CASA_DO_GUARDAR = Path('$D')#" $D/janela/roteiro.py
grep -nE '^(D|R|CHROME|LOGIN|TELA|PORTA|PUB|DEPURAR)=' $D/janela/login.sh; grep -c 'MAP \*' $D/janela/chrome.sh
openssl req -x509 -newkey rsa:2048 -nodes -keyout $D/k.pem -out $D/c.pem -days 2 -subj /CN=x 2>/dev/null; cat $D/k.pem $D/c.pem > $D/kc.pem
python3 $D/falso.py 4552 $D/kc.pem $D/acessos.log & F=$!
trap '$D/janela/login.sh parar; tailscale serve --https=8479 off 2>/dev/null; kill $F' EXIT
for _ in $(seq 40); do $D/janela/login.sh ligar && break; sleep 8; done; $D/janela/login.sh estado | grep -q "página: active" || { echo "SEM FOLGA no ensaio"; exit 1; }
~/video-venv/bin/python $D/ensaio.py; fim=$?; cat $D/acessos.log; echo "chave ou senha no log: $(journalctl --user -u ensaio-facebook-chrome -u ensaio-facebook-login --since -10min | grep -cE "EAA|abc")"
exit $fim
