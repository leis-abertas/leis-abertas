"""Prepara/reconcilia uma edição pelo PDF geométrico; não consulta Git.

Por padrão grava somente candidatos e manifesto. --aplicar preserva cada versão anterior
por hash antes de substituir/remover documentos da mesma fonte/edição. Norma publicada que
mudaria de caminho ou de conteúdo, além das impressões e do baixado_em, só é substituída com
--confirmar-substituicao CODIGO; enquanto faltar uma confirmação, nada da edição é gravado.
A única rede é a de --aplicar: a cópia do PDF no Internet Archive, se nenhuma norma a cita.
Ato com "cabeçalho normativo não reconhecido" só é liberado por --revisao (veja scripts/README.md).
"""
import argparse
import fcntl
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid
sys.path.insert(0, str(Path(__file__).resolve().parent))
import baixar_municipal as municipal
import copia_original
import registro_edicoes
from auditar_municipal import metadados
from classificador_municipal import CLASSIFICADOR_SHA, PENDENTE, classificar, numero_da_epigrafe
from comparar_normas_municipais import linhas_diferentes, sem_impressoes
from comum import yaml_str
from extrair_diario_municipal import VERSAO, SHA_EXTRATOR, caminhos_cache

REPO = Path(__file__).resolve().parent.parent


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def salvar(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name(p.name+".tmp")
    t.write_text(json.dumps(d,ensure_ascii=False,indent=2))
    t.replace(p)


def sem_caminhos_locais(valor, raiz, manifesto):
    """Os dados do manifesto sem o caminho da máquina: relativo à raiz ou, fora dela, à pasta do manifesto."""
    if isinstance(valor, dict):
        return {k: sem_caminhos_locais(v, raiz, manifesto) for k, v in valor.items()}
    if isinstance(valor, list):
        return [sem_caminhos_locais(v, raiz, manifesto) for v in valor]
    if not isinstance(valor, str) or not Path(valor.split("\n", 1)[0]).is_absolute():
        return valor
    for base in (raiz, raiz.resolve(), manifesto.parent, manifesto.parent.resolve()):
        if Path(valor).is_relative_to(base):
            return str(Path(valor).relative_to(base))
    # shortcut: de um arquivo fora das duas pastas fica só o nome; o completar_copias não o acha
    return Path(valor).name


def salvar_manifesto(manifesto, dados, raiz):
    salvar(manifesto, sem_caminhos_locais(dados, raiz, manifesto))


def arquivos_da_fonte(raiz,fonte):
    r=subprocess.run(["rg", "-l", "-F", "--follow", "--no-ignore",
         "--glob", "*.md", "--glob", "!_*",
                      "fonte: "+yaml_str(fonte),str(raiz/"municipais")],capture_output=True,text=True)
    if r.returncode not in (0,1):
        raise RuntimeError(r.stderr)
    return [Path(x) for x in r.stdout.splitlines() if x]


def registrar_ledger(raiz,dados,manifesto):
    anteriores={r["arquivo"]:r for r in dados["anteriores"]}
    def relativo(path):
        path=Path(path).resolve()
        try:return str(path.relative_to(raiz.resolve()))
        except ValueError:return str(path)
    destinos=[]
    for acao in dados["acoes"]:
        if acao["acao"] in ("gravar","preservar_referencia"):
            destino=raiz/acao["destino"]
            if digest(destino)!=acao["sha256"]:
                raise RuntimeError("destino mudou antes do ledger: "+str(destino))
            anterior=anteriores.get(acao["destino"])
            destinos.append({"acao":"referencia_parcial" if acao["acao"]=="preservar_referencia" else
                             ("novo" if anterior is None else "modificado" if anterior["sha256"]!=acao["sha256"] else "inalterado"),
                             "arquivo":acao["destino"],"codigo":acao["codigo"],"sha256":acao["sha256"],
                             "sha256_bloco":(json.loads(destino.read_text()).get("sha256_bloco") if acao["acao"]=="preservar_referencia"
                                               else acao.get("prova_bloco",{}).get("sha256_bloco")),
                             "cobertura":acao.get("cobertura")})
        else:
            anterior=anteriores[acao["arquivo"]]
            destinos.append({"acao":"retirado","arquivo":acao["arquivo"],"codigo":acao["codigo"],
                             "sha256_anterior":anterior["sha256"],"motivo":acao["motivo"],
                             "sha256_bloco":acao.get("prova_bloco",{}).get("sha256_bloco")})
    snapshots=[]
    for anterior in dados["anteriores"]:
        snapshot=Path(dados["backup"])/anterior["sha256"]/anterior["arquivo"]
        if digest(snapshot)!=anterior["sha256"]:
            raise RuntimeError("snapshot diverge antes do ledger: "+str(snapshot))
        snapshots.append({"arquivo_anterior":anterior["arquivo"],"snapshot":relativo(snapshot),"sha256":anterior["sha256"]})
    registro={k:dados.get(k) for k in ("fonte","data_circulacao","sha256_pdf","extrator","sha256_classificador")}
    registro.update({"copia_pdf":dados.get("copia_pdf"),"cache_metadados":relativo(dados["cache_metadados"]),
                     "manifesto":relativo(manifesto),"sha256_manifesto":digest(manifesto),
                     "destinos":destinos,"snapshots":snapshots,
                     "referencias_parciais":[{k:r.get(k) for k in ("codigo","cobertura","sha256","vinculos_mesma_edicao")} for r in dados.get("referencias_parciais",[])],
                     "provas":[{k:r.get(k) for k in ("fonte","codigo","sha256_bloco","classificacao")} for r in dados.get("provas_especificas_aceitas",[])],
                     "revisao":({"arquivo":relativo(dados["revisao_independente"]["arquivo"]),
                                 "sha256":dados["revisao_independente"]["sha256"]} if dados.get("revisao_independente") else None),
                     "aplicado_em":dados["aplicado_em"]})
    meta=json.loads(Path(dados["cache_metadados"]).read_text())
    registro["sha256_extrator"]=meta.get("sha256_extrator")
    registro["fingerprints_historicos_ausentes"]=[k for k in ("sha256_extrator","sha256_classificador") if not registro.get(k)]
    registro["sha256_texto_pdf"]=meta["sha256_texto"]
    registro["id"]=hashlib.sha256(json.dumps(registro,sort_keys=True).encode()).hexdigest()
    ledger=raiz/"municipais/_reparos_colunas.json"
    with ledger.with_suffix(".json.lock").open("a") as trava:
        fcntl.flock(trava,fcntl.LOCK_EX)
        atual=json.loads(ledger.read_text()) if ledger.exists() else {}
        registros=atual.setdefault("reconciliacoes",[])
        if not any(r.get("id")==registro["id"] for r in registros):
            registros.append(registro)
        salvar(ledger,atual)
    return ledger


def diferenca_da_publicada(arquivo,publicada,destino,gerada):
    """Caminho novo e/ou linhas diferentes; vazio se só as impressões mudam."""
    partes=[] if destino==arquivo else ["caminho novo: "+destino]
    antes,depois=sem_impressoes(publicada),sem_impressoes(gerada)
    if antes!=depois:
        partes.append(linhas_diferentes(antes,depois))
    return "\n".join(partes)


def avaliar_substituicoes(publicadas,candidatos,confirmados):
    """publicadas: (arquivo, código, bytes); candidatos: {código: (destino, bytes)}. Devolve (substituições, falhas)."""
    substituicoes=[]
    falhas=[]
    for arquivo,codigo,conteudo in publicadas:
        if codigo not in candidatos:
            continue
        detalhe=diferenca_da_publicada(arquivo,conteudo,*candidatos[codigo])
        if not detalhe:
            continue
        confirmada=codigo in confirmados
        substituicoes.append({"arquivo":arquivo,"codigo":codigo,"detalhe":detalhe,"confirmada":confirmada})
        if not confirmada:
            falhas.append({"arquivo":arquivo,"codigo":codigo,
                           "erro":"substituição de norma publicada exige --confirmar-substituicao"})
    for codigo in sorted(set(confirmados)-{s["codigo"] for s in substituicoes}):
        falhas.append({"codigo":codigo,"erro":"confirmação de substituição sem diferença; retire a opção desse código"})
    return substituicoes,falhas


def falha_do_ato(ato,sha256_bloco):
    falha={"codigo":ato.codigo,"erro":ato.erro,**({"cabecalho":ato.cabecalho} if ato.cabecalho else {})}
    if ato.erro==PENDENTE:
        falha["sha256_bloco"]=sha256_bloco  # é o que o registro de liberação repete
    return falha


def recusa_de_liberacao(codigo,pendentes,publicados):
    """Motivo para não liberar o alerta de cabeçalho do código; vazio se pode."""
    if codigo in publicados:
        return "liberação recusada: código de norma publicada"
    if codigo not in pendentes:
        return "liberação recusada: código sem erro de cabeçalho"
    return ""


def uf_da_edicao(atos):
    """A do primeiro ato gravável, como na coleta; sem nenhum, a de qualquer ato."""
    return (next((a.uf for a in atos if a.norma), None) or next((a.uf for a in atos if a.cobertura), None)
            or next((a.uf for a in atos if a.uf), None))


def copia_da_edicao(pdf, anteriores, atos, data):
    """URL do PDF no Internet Archive."""
    return copia_original.url_da_copia(Path(pdf).read_bytes(), [p.read_text() for p in anteriores],
                                       uf_da_edicao(atos), data.year, Path(pdf).name)


def preparar(pdf,fonte,data,raiz,saida,aplicar=False,nao_normativos_confirmados=(),revisao=None,citacoes_confirmadas=(),
             substituicoes_confirmadas=()):
    data=dt.date.fromisoformat(data)
    if data>dt.date.today():
        raise RuntimeError("data de circulação futura")
    chave=hashlib.sha256(fonte.encode()).hexdigest()
    trabalho=saida/chave/VERSAO/uuid.uuid4().hex
    trabalho.mkdir(parents=True,exist_ok=True)
    manifesto=trabalho/"manifesto.json"
    anteriores=arquivos_da_fonte(raiz,fonte)
    municipal.RAIZ=str(raiz/"municipais")
    municipal.MUNICIPIOS.clear()
    municipal.municipios_ibge()
    texto=municipal.texto_do_pdf(str(pdf))
    # os cabeçalhos herdam a cópia da edição dos documentos substituídos, sem rede
    municipal.EXTRACAO_ATUAL["copia"]=copia_original.preservar([p.read_text() for p in anteriores],Path(pdf).read_bytes())
    municipal.RAIZ=str(trabalho/"municipais")
    blocos={};falhas=[];referencias=[]
    atos=list(classificar(texto,municipal.MUNICIPIOS,data))
    for ato in atos:
        codigo=ato.codigo
        if codigo in blocos:
            falhas.append({"codigo":codigo,"erro":"código repetido na mesma edição; exige revisão"})
            continue
        blocos[codigo]={"uf":ato.uf,"municipio":ato.municipio,"titulo":ato.titulo,"tipo":ato.tipo,
                       "sha256_bloco":hashlib.sha256(ato.bloco.encode()).hexdigest()}
        if ato.cobertura:
            referencia=municipal.gravar_referencia(ato,data,fonte)
            referencias.append({"codigo":codigo,"cobertura":ato.cobertura,"arquivo":str(referencia),"sha256":digest(referencia)})
            blocos[codigo]["cobertura"]=ato.cobertura
        elif ato.erro:
            falhas.append(falha_do_ato(ato,blocos[codigo]["sha256_bloco"]))
        elif ato.norma:
            try:
                municipal.gravar(ato,data,fonte)
            except Exception as e:
                falhas.append({"codigo":codigo,"erro":str(e)})
    novos={}
    for p in (trabalho/"municipais").glob("*/*/**/*.md"):
        meta=metadados(p.read_text())
        codigo=meta["codigo_identificador"]
        if codigo in novos:
            falhas.append({"codigo":codigo,"erro":"mais de um candidato para mesma identidade"})
        novos[codigo]=p
    aceites_citacoes=set()
    aceites_retiradas=set()
    provas_aceitas=[]
    if revisao:
        revisado=json.loads(Path(revisao).read_text())
        if not isinstance(revisado,dict):
            raise RuntimeError("revisão exige registros por fonte+código+SHA do bloco")
        pendentes={f["codigo"] for f in falhas if f["erro"]==PENDENTE}
        publicados={metadados(p.read_text()).get("codigo_identificador") for p in anteriores}
        for registro in revisado.get("alertas",[]):
            if registro.get("fonte")!=fonte or not registro.get("confirmar_alerta_cabecalho"):
                continue
            codigo=registro.get("codigo")
            recusa=recusa_de_liberacao(codigo,pendentes,publicados)
            if not recusa and blocos[codigo]["sha256_bloco"]!=registro.get("sha256_bloco"):
                recusa="SHA do bloco diverge da revisão específica"
            if recusa:
                falhas.append({"codigo":codigo,"erro":recusa})
                continue
            aceites_citacoes.add(codigo)
            provas_aceitas.append(registro)
        for registro in revisado.get("retiradas",[]):
            if registro.get("fonte")!=fonte or not registro.get("confirmar_retirada"):
                continue
            codigo=registro.get("codigo")
            anterior=raiz/registro["arquivo_anterior"]
            if (blocos.get(codigo,{}).get("sha256_bloco")!=registro.get("sha256_bloco")
                    or anterior not in anteriores or digest(anterior)!=registro.get("sha256_anterior")):
                falhas.append({"codigo":codigo,"erro":"bloco/documento anterior diverge da revisão de retirada"})
                continue
            aceites_retiradas.add(codigo)
            provas_aceitas.append(registro)
    for codigo in set(citacoes_confirmadas)-aceites_citacoes:
        falhas.append({"codigo":codigo,"erro":"confirmação de citação sem prova específica válida"})
    for codigo in set(nao_normativos_confirmados)-aceites_retiradas:
        falhas.append({"codigo":codigo,"erro":"confirmação de retirada sem prova específica válida"})
    citacoes_confirmadas=sorted(aceites_citacoes)
    nao_normativos_confirmados=sorted(aceites_retiradas)
    falhas=[f for f in falhas if not (f.get("erro")==PENDENTE
                                   and f.get("codigo") in aceites_citacoes)]
    for referencia in referencias:
        caminho=Path(referencia["arquivo"])
        conteudo=json.loads(caminho.read_text())
        vinculos=[]
        if conteudo.get("numero"):
            for codigo,candidato in novos.items():
                norma=blocos[codigo]
                if (numero_da_epigrafe(norma["titulo"])==conteudo["numero"]
                        and norma["tipo"]==conteudo.get("tipo")
                        and norma["municipio"]==conteudo.get("municipio")
                        and norma["uf"]==conteudo.get("uf")):
                    vinculos.append({"codigo":codigo,"destino":str(candidato.relative_to(trabalho))})
        conteudo["vinculos_mesma_edicao"]=vinculos
        salvar(caminho,conteudo)
        referencia["vinculos_mesma_edicao"]=vinculos
        referencia["sha256"]=digest(caminho)
    for p in anteriores:
        codigo=metadados(p.read_text()).get("codigo_identificador")
        if codigo not in blocos:
            falhas.append({"arquivo":str(p),"codigo":codigo,"erro":"documento anterior sem código no PDF reconstruído"})
    for p in anteriores:
        codigo=metadados(p.read_text()).get("codigo_identificador")
        if codigo in blocos and codigo not in novos and codigo not in nao_normativos_confirmados:
            falhas.append({"arquivo":str(p),"codigo":codigo,
                           "erro":"retirada não normativa exige revisão explícita do bloco oficial"})
    acoes=[]
    destinos=set()
    for codigo,p in novos.items():
        rel=p.relative_to(trabalho)
        destino=raiz/rel
        destinos.add(destino)
        if destino.exists() and destino not in anteriores:
            falhas.append({"codigo":codigo,"arquivo":str(destino),"erro":"colisão com documento de outra fonte; não substituir"})
        acoes.append({"acao":"gravar","codigo":codigo,"candidato":str(p),"destino":str(rel),"sha256":digest(p),
                      "prova_bloco":blocos[codigo]})
    for referencia in referencias:
        candidato=Path(referencia["arquivo"])
        acoes.append({"acao":"preservar_referencia","codigo":referencia["codigo"],
                      "candidato":str(candidato),"destino":str(candidato.relative_to(trabalho)),
                      "sha256":referencia["sha256"],"cobertura":referencia["cobertura"]})
    antigos=[]
    publicadas=[]
    for p in anteriores:
        conteudo=p.read_bytes()
        meta=metadados(conteudo.decode("utf-8"));codigo=meta.get("codigo_identificador")
        publicadas.append((str(p.relative_to(raiz)),codigo,conteudo))
        registro={"arquivo":str(p.relative_to(raiz)),"sha256":hashlib.sha256(conteudo).hexdigest(),"codigo":codigo,
                  "numero":meta.get("numero"),"municipio":meta.get("municipio"),
                  "candidatos_mesmo_tipo_numero":[
                      {"codigo":c,"destino":str(n.relative_to(trabalho))}
                      for c,n in novos.items()
                      if (lambda m: m.get("numero")==meta.get("numero") and m.get("tipo")==meta.get("tipo"))(
                          metadados(n.read_text()))]}
        antigos.append(registro)
        if p not in destinos:
            acoes.append({"acao":"retirar_caminho_anterior","arquivo":str(p.relative_to(raiz)),"codigo":codigo,
                          "motivo":"nova rota/título/código confirmado" if codigo in novos else "código sem candidato integral; classificação exige revisão",
                          "prova_bloco":blocos.get(codigo)})
    candidatos={c:(str(p.relative_to(trabalho)),p.read_bytes()) for c,p in novos.items()}
    substituicoes,pendencias=avaliar_substituicoes(publicadas,candidatos,substituicoes_confirmadas)
    falhas+=pendencias
    tx,mt=caminhos_cache(pdf)
    dados={"estado":"preparado" if not falhas else "requer_revisao","extrator":VERSAO,"sha256_extrator":SHA_EXTRATOR,
           "sha256_classificador":CLASSIFICADOR_SHA,
           "fonte":fonte,"data_circulacao":str(data),"pdf":str(pdf),"sha256_pdf":digest(pdf),
           "cache_texto":str(tx),"cache_metadados":str(mt),"anteriores":antigos,"novos":len(novos),
           "provas_especificas_aceitas":provas_aceitas,"referencias_parciais":referencias,"atos_no_pdf":len(blocos),"nao_normativos_confirmados":list(nao_normativos_confirmados),"citacoes_confirmadas":list(citacoes_confirmadas),"substituicoes":substituicoes,"acoes":acoes,"falhas":falhas,"preparado_em":dt.datetime.now().isoformat()}
    if revisao:
        revisao_destino=trabalho/"revisao-independente.json"
        shutil.copyfile(revisao,revisao_destino)
        dados["revisao_independente"]={"arquivo":str(revisao_destino),"sha256":digest(revisao_destino)}
    salvar_manifesto(manifesto,dados,raiz)
    if aplicar and not falhas:
        # antes de mexer nas normas: uma interrupção no envio não deixa a edição alterada e sem registro
        dados["uf"]=uf_da_edicao(atos)  # o completar_copias_do_registro.py a lê do manifesto
        dados["copia_pdf"]=copia_da_edicao(pdf,anteriores,atos,data)
        backup=raiz/"municipais/_referencias/reconciliacao-geometria"/VERSAO/dados["sha256_pdf"]
        for registro in antigos:
            origem=raiz/registro["arquivo"]
            if digest(origem)!=registro["sha256"]:
                raise RuntimeError("documento mudou durante preparação; preservar e repetir")
            destino=backup/registro["sha256"]/registro["arquivo"]
            destino.parent.mkdir(parents=True,exist_ok=True)
            if not destino.exists():
                shutil.copy2(origem,destino)
        dados["estado"]="aplicando"
        dados["backup"]=str(backup)
        salvar_manifesto(manifesto,dados,raiz)
        for acao in acoes:
            if acao["acao"] in ("gravar","preservar_referencia"):
                origem=Path(acao["candidato"]);destino=raiz/acao["destino"]
                if digest(origem)!=acao["sha256"]:
                    raise RuntimeError("candidato mudou; não aplicar")
                destino.parent.mkdir(parents=True,exist_ok=True)
                tmp=destino.with_name(destino.name+".tmp")
                shutil.copyfile(origem,tmp)
                tmp.replace(destino)
        for acao in acoes:
            if acao["acao"]=="retirar_caminho_anterior":
                (raiz/acao["arquivo"]).unlink()
        dados["estado"]="aplicado"
        dados["aplicado_em"]=dt.datetime.now().isoformat()
        salvar_manifesto(manifesto,dados,raiz)
        registrar_ledger(raiz,dados,manifesto)
        registro_edicoes.registrar(raiz/"municipais",registro_edicoes.linha_da_edicao(
            fonte,data,registro_edicoes.JA_ATUAL,atos,aceites_citacoes))
    return dados,manifesto


def relatar_substituicoes(substituicoes):
    for s in substituicoes:
        situacao="confirmada" if s["confirmada"] else "exige confirmação"
        print(f"substituição ({situacao}): {s['arquivo']} | codigo_identificador {s['codigo']}")
        print(s["detalhe"])


def relatar_recusa(falhas):
    print("reconciliação não aplicada; nada foi gravado:")
    for f in falhas:
        print(f"- {f.get('codigo') or f.get('arquivo')}: {f['erro']}")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf",type=Path,required=True)
    ap.add_argument("--fonte",required=True)
    ap.add_argument("--data",required=True,help="data oficial de circulação ISO")
    ap.add_argument("--raiz",type=Path,default=REPO)
    ap.add_argument("--saida",type=Path,default=REPO/"municipais/_indice/_reconciliacao-geometria")
    ap.add_argument("--aplicar",action="store_true")
    ap.add_argument("--confirmar-citacao",action="append",default=[],metavar="CODIGO",help="exige que --revisao libere este código; sozinho não libera; repetível")
    ap.add_argument("--revisao",type=Path,help="JSON que libera alertas de cabeçalho e retiradas, por código; preservado junto ao manifesto")
    ap.add_argument("--confirmar-nao-normativo",action="append",default=[],metavar="CODIGO",
                    help="código cuja retirada foi revisada no bloco oficial; repetível")
    ap.add_argument("--confirmar-substituicao",action="append",default=[],metavar="CODIGO",
                    help="código cuja norma publicada pode ser substituída pela gerada; repetível")
    a=ap.parse_args()
    if a.aplicar:
        copia_original.ativar()
    d,p=preparar(a.pdf,a.fonte,a.data,a.raiz,a.saida,a.aplicar,a.confirmar_nao_normativo,a.revisao,a.confirmar_citacao,
                 a.confirmar_substituicao)
    relatar_substituicoes(d["substituicoes"])
    if a.aplicar and d["falhas"]:
        relatar_recusa(d["falhas"])
    print(json.dumps({"estado":d["estado"],"anteriores":len(d["anteriores"]),"novos":d["novos"],"falhas":len(d["falhas"]),"manifesto":str(p)},ensure_ascii=False))
    return int(bool(d["falhas"]))

if __name__=="__main__":
    raise SystemExit(main())
