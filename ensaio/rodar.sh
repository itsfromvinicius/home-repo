#!/bin/bash
cd "$(dirname "$0")/.."; D=$PWD/ensaio
mkdir -p ~/video-dados/persona/posts ~/home-repo/scripts; echo '{}' > ~/video-dados/persona/posts/robo-pc.json
echo "import os,sys,time; open(os.path.expanduser('~/avisos'),'a').write(' '.join(sys.argv[1:])+chr(10)); time.sleep(30)" > ~/home-repo/scripts/crew.py
rm -rf $D/vez $D/janela $D/em-uso-teste $D/*.png $D/acessos.log; cp -r scripts/robo_facebook/janela $D/janela; cp -r $D/em-uso $D/em-uso-teste
for j in janela em-uso-teste; do
sed -i 's#^OPCOES=(#&--test-type "--host-resolver-rules=MAP * 127.0.0.1:4552" --ignore-certificate-errors --disable-quic #' $D/$j/chrome.sh; echo "$j: só a página falsa: $(grep -c 'MAP \*' $D/$j/chrome.sh)"
done
sed -i "s#^GUARDAR = .*#GUARDAR = ('python3', '$D/guarda_falsa.py')#; s#^CASA_DO_GUARDAR = .*#CASA_DO_GUARDAR = Path('$D')#" $D/janela/roteiro.py
openssl req -x509 -newkey rsa:2048 -nodes -keyout $D/k.pem -out $D/c.pem -days 2 -subj /CN=x 2>/dev/null; cat $D/k.pem $D/c.pem > $D/kc.pem
python3 $D/falso.py 4552 $D/kc.pem $D/acessos.log & F=$!
trap '$D/janela/login.sh parar; $D/janela/login.sh tiktok parar; kill $F' EXIT
$D/janela/login.sh ligar || exit 1
~/video-venv/bin/python $D/ensaio.py || { cat $D/acessos.log; exit 1; }
~/video-venv/bin/python $D/redes.py; fim=$?
sort $D/acessos.log | uniq -c; echo "chave ou senha no log: $(journalctl --user -u 'robo-*' --since -20min | grep -cE 'EAA|abc')"
exit $fim
