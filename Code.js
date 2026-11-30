// Central de Analise OAB/PB - tela das estagiarias para pedir analise do caso, proposta de acordo e peticao.
// Roda como quem acessa (USER_ACCESSING): cada acao fica gravada com a conta de quem fez.
// Tudo fica no Drive: o registro (planilha "Central de Analise - Registro") e uma pasta por pedido.
// Quem analisa e uma tarefa do Claude na conta do Procurador; este app so registra pedidos e mostra resultados.
// Nao envia nada a advogado, nao protocola e nao chama servico externo.
const VERSAO = '1.2.2';
const REGISTRO_ID = '1Kz398xWNu96Wkovz3Hm7X7rLwL5AmWafuNJlkfdkzqs';
const BASE_GERADOR_ID = '1xiktyzuA2CsKuPExFOa8pNioaz0yF9VplWd9nAIqiPk';
const PASTA_PEDIDOS_ID = '1b6fi5TvZzxQSHfvj0p4qAFBW8sOS9hbJ';
const GERADOR_URL = 'https://script.google.com/macros/s/AKfycby2sbZEOn7FdI5oHCGV-SrziTXrEQAvRFfKb90pGuyge6fZucRhCr-XC5Jcdna9FPezUQ/exec';
const COLUNAS = ['id', 'criado_em', 'solicitante', 'inscricao', 'tipo', 'subtipo', 'observacao', 'estado', 'etapa',
  'atualizado_em', 'resumo', 'pasta_id', 'minuta_id', 'cruzamento_id', 'ref_pedido', 'sessao', 'tentativas',
  'decisoes_procurador', 'progresso', 'escopo', 'aceite'];
const TIPOS = ['proposta', 'peticao'];
const SUBTIPOS = ['', 'suspensao', 'extincao', 'desbloqueio', 'personalizada'];
// 1.2.0 (29/11/2026): nivel da analise escolhido em caixas; a observacao continua dado, nunca instrucao.
const ESCOPOS = ['executadas', 'nao_executadas', 'prescritas'];
const MIN_DESCRICAO_PERSONALIZADA = 20;
const PRAZO_MAX_VENCIMENTO_DIAS = 45;
const ABERTOS = ['RECEBIDO', 'EM_ANALISE', 'AGUARDANDO_SISTEMA'];
const ACOES_REGISTRAVEIS = ['copiou_minuta', 'abriu_gerador', 'abriu_gerador_peticao'];
const TETO_POR_HORA = 10;       // pedidos por pessoa por hora
const TETO_ABERTOS = 6;         // pedidos em aberto por pessoa
const TETO_TEXTO = 200000;

function doGet() {
  let u = null, falha = null;
  try { u = usuario_(); } catch (erro) { falha = erro; }
  if (!u) return paginaAcesso_(falha);
  return HtmlService.createHtmlOutputFromFile('Index').setTitle('Central de Análise OAB/PB ' + VERSAO)
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

// Gmail ignora pontos e o sufixo +algo no nome da conta: carla.rahyanne4@ e carlarahyanne4@ são a mesma pessoa.
function normalizarConta_(email) {
  let e = String(email || '').trim().toLowerCase();
  const m = e.match(/^([^@]+)@(gmail\.com|googlemail\.com)$/);
  if (m) e = m[1].split('+')[0].replace(/\./g, '') + '@gmail.com';
  return e;
}

function escapar_(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}

// Página de acesso negado que diz a causa real e qual conta o Google entregou (antes, qualquer falha virava "não autorizada").
function paginaAcesso_(falha) {
  const codigo = String((falha && falha.message) || 'ACESSO_ERRO');
  let conta = '';
  try { conta = String(Session.getActiveUser().getEmail() || ''); } catch (e) { conta = ''; }
  let url = '';
  try { url = ScriptApp.getService().getUrl(); } catch (e) { url = ''; }
  const trocar = 'https://accounts.google.com/AccountChooser?continue=' + encodeURIComponent(url);
  let causa;
  if (codigo === 'ACESSO_SEM_CONTA') {
    causa = '<p>O Google não informou qual conta está usando a Central. Isso costuma acontecer quando o navegador está com <b>mais de uma conta Google aberta</b>.</p>';
  } else if (codigo === 'ACESSO_FORA_DA_LISTA') {
    causa = '<p>A conta <b>' + escapar_(conta) + '</b> não está na lista de pessoas autorizadas.</p>' +
      '<p>Se você usa outra conta para o Jurídico (a mesma do Gerador de Acordos), entre com ela. Com várias contas abertas no navegador, o Google pode ter escolhido a conta errada.</p>';
  } else {
    causa = '<p>Não foi possível conferir o acesso agora (' + escapar_(codigo) + '). Tente de novo em instantes.</p>';
  }
  try { evento_(conta || '(sem conta)', '', 'acesso_negado', codigo + (falha && falha.detalhe ? ' · ' + falha.detalhe : '')); } catch (e) { /* registro é o melhor esforço */ }
  return HtmlService.createHtmlOutput('<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Acesso restrito</title></head>' +
    '<body style="font-family:system-ui,sans-serif;padding:2rem;max-width:40rem;line-height:1.5"><h1>Acesso restrito</h1>' + causa +
    '<p><b>O que fazer:</b> clique em <a href="' + escapar_(trocar) + '" target="_top">entrar com a conta certa</a>, ou abra a Central numa janela anônima e entre só com a conta do Jurídico.</p>' +
    '<p>Se ainda assim não abrir, mande ao Procurador um print desta tela.</p>' +
    '<p style="color:#666;font-size:.85rem">Conta detectada: ' + escapar_(conta || '(nenhuma)') + ' · motivo: ' + escapar_(codigo) + ' · Central ' + VERSAO + '</p></body></html>')
    .setTitle('Acesso restrito').addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

// Lista de autorizados do Gerador de Acordos (aba UsuariosAutorizados): uma fonte só.
// Espelho nas propriedades do script: se a leitura da lista falhar, vale a última lista lida com sucesso.
function autorizados_() {
  let props = null;
  try { props = PropertiesService.getScriptProperties(); } catch (e) { props = null; }
  try {
    const linhas = SpreadsheetApp.openById(BASE_GERADOR_ID).getSheetByName('UsuariosAutorizados').getDataRange().getValues();
    const cab = linhas[0].map((c) => String(c).trim().toLowerCase());
    const iEmail = cab.indexOf('email'), iNome = cab.indexOf('nome'), iPapel = cab.indexOf('papel'), iAtivo = cab.indexOf('ativo');
    const lista = linhas.slice(1).filter((l) => String(l[iEmail]).trim()).map((l) => ({
      chave: normalizarConta_(l[iEmail]), nome: String(l[iNome] || '').trim(),
      papel: String(l[iPapel] || '').trim().toLowerCase(), ativo: String(l[iAtivo] || '').trim().toLowerCase() !== 'nao' }));
    const json = JSON.stringify(lista);
    try { if (props && props.getProperty('AUTORIZADOS_ESPELHO') !== json) props.setProperty('AUTORIZADOS_ESPELHO', json); } catch (e) { /* espelho é o melhor esforço */ }
    return lista;
  } catch (erro) {
    const espelho = props ? props.getProperty('AUTORIZADOS_ESPELHO') : null;
    if (espelho) return JSON.parse(espelho);
    const e = new Error('ACESSO_LISTA_ILEGIVEL'); e.detalhe = String(erro && erro.message || erro).slice(0, 200); throw e;
  }
}

function usuario_() {
  const email = String(Session.getActiveUser().getEmail() || '').trim().toLowerCase();
  if (!email) throw new Error('ACESSO_SEM_CONTA');
  const chave = normalizarConta_(email);
  const cache = CacheService.getUserCache();
  const guardado = cache.get('usuario');
  if (guardado) {
    const u = JSON.parse(guardado);
    if (u.chave === chave) return u;
  }
  const achado = autorizados_().find((a) => a.chave === chave && a.ativo);
  if (!achado) throw new Error('ACESSO_FORA_DA_LISTA');
  const u = { email: email, chave: chave, nome: achado.nome || email, papel: achado.papel };
  cache.put('usuario', JSON.stringify(u), 300);
  return u;
}

function aba_(nome) {
  const aba = SpreadsheetApp.openById(REGISTRO_ID).getSheetByName(nome);
  if (!aba) throw new Error('REGISTRO_INCOMPLETO');
  return aba;
}

// Colunas novas entram no cabecalho sem mexer nas existentes (idempotente).
function garantirCabecalho_() {
  const aba = aba_('Pedidos');
  const atual = aba.getRange(1, 1, 1, COLUNAS.length).getValues()[0].map(String);
  COLUNAS.forEach((nome, i) => { if (!atual[i]) aba.getRange(1, i + 1).setValue(nome); });
}

// Texto digitado nunca vira formula na planilha.
function celula_(valor) {
  const s = String(valor == null ? '' : valor);
  return /^[=+\-@\t\r]/.test(s) ? "'" + s : s;
}

function evento_(conta, pedido, acao, detalhe) {
  aba_('Eventos').appendRow([new Date(), conta, pedido, acao, celula_(String(detalhe || '').slice(0, 500))]);
}

function lerPedidos_() {
  const aba = aba_('Pedidos');
  const ultima = aba.getLastRow();
  if (ultima < 2) return [];
  return aba.getRange(2, 1, ultima - 1, COLUNAS.length).getValues().map((linha, i) => {
    const p = { linha: i + 2 };
    COLUNAS.forEach((c, j) => { p[c] = linha[j] instanceof Date ? linha[j].toISOString() : linha[j]; });
    return p;
  }).filter((p) => p.id);
}

function visiveis_(usuario) {
  const todos = lerPedidos_();
  const ve = usuario.papel === 'administrador' || usuario.papel === 'autorizador';
  return todos.filter((p) => ve || normalizarConta_(p.solicitante) === usuario.chave);
}

function paraTela_(p) {
  return { id: String(p.id), criadoEm: String(p.criado_em), solicitante: String(p.solicitante), inscricao: String(p.inscricao),
    tipo: String(p.tipo), subtipo: String(p.subtipo), observacao: String(p.observacao), estado: String(p.estado),
    etapa: Number(p.etapa) || 0, atualizadoEm: String(p.atualizado_em), resumo: String(p.resumo),
    temMinuta: !!p.minuta_id, temCruzamento: !!p.cruzamento_id, ref: String(p.ref_pedido),
    decisoes: String(p.decisoes_procurador), progresso: String(p.progresso || ''),
    escopo: String(p.escopo || 'executadas').split(',').filter(Boolean), aceite: String(p.aceite || '') };
}

function iniciar() {
  const usuario = usuario_();
  return { usuario: { nome: usuario.nome, papel: usuario.papel }, versao: VERSAO, geradorUrl: GERADOR_URL, pedidos: listarPedidos() };
}

function listarPedidos() {
  const usuario = usuario_();
  return visiveis_(usuario).slice(-40).reverse().map(paraTela_);
}

function validar_(dados) {
  // Forma canonica, igual a do Cadastro da Advocacia e do Protheus: 12345 ou 32436-B (a letra faz parte da inscricao).
  const m = /^0*(\d{1,6})-?([A-Z])?$/.exec(String(dados && dados.inscricao || '').replace(/[.\s]/g, '').toUpperCase());
  if (!m) throw new Error('Informe a inscrição como está na carteira da OAB (ex.: 12345 ou 32436-B).');
  const inscricao = m[1] + (m[2] ? '-' + m[2] : '');
  const tipo = String(dados.tipo || '');
  if (TIPOS.indexOf(tipo) < 0) throw new Error('Escolha proposta de acordo ou petição.');
  const subtipo = tipo === 'peticao' ? String(dados.subtipo || '') : '';
  if (SUBTIPOS.indexOf(subtipo) < 0 || (tipo === 'peticao' && !subtipo)) throw new Error('Escolha qual petição.');
  const observacao = String(dados.observacao || '').trim().slice(0, 1000);
  if (/(^|\D)(\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11})(\D|$)/.test(observacao)) throw new Error('Não informe CPF. A inscrição basta.');
  if (subtipo === 'personalizada' && observacao.length < MIN_DESCRICAO_PERSONALIZADA) {
    throw new Error('Petição personalizada: descreva a petição e o pedido (pelo menos ' + MIN_DESCRICAO_PERSONALIZADA + ' caracteres).');
  }
  const pedidos = Array.isArray(dados.escopo) ? dados.escopo.map(String) : String(dados.escopo || 'executadas').split(',');
  const escopo = ESCOPOS.filter((e) => pedidos.indexOf(e) >= 0);
  if (!escopo.length) throw new Error('Marque ao menos um nível de análise.');
  return { inscricao, tipo, subtipo, observacao, escopo: escopo.join(','), ref: String(dados.ref || '') };
}

function criarPedido(dados) {
  const usuario = usuario_();
  const d = validar_(dados);
  const trava = LockService.getScriptLock();
  trava.waitLock(20000);
  try {
    garantirCabecalho_();
    const todos = lerPedidos_();
    const meus = todos.filter((p) => normalizarConta_(p.solicitante) === usuario.chave);
    const horaAtras = Date.now() - 3600000;
    if (meus.filter((p) => new Date(p.criado_em).getTime() > horaAtras).length >= TETO_POR_HORA) {
      throw new Error('Limite de ' + TETO_POR_HORA + ' pedidos por hora atingido. Tente mais tarde.');
    }
    if (meus.filter((p) => ABERTOS.indexOf(String(p.estado)) >= 0).length >= TETO_ABERTOS) {
      throw new Error('Você já tem ' + TETO_ABERTOS + ' pedidos em andamento. Aguarde algum ficar pronto.');
    }
    const repetido = todos.find((p) => ABERTOS.indexOf(String(p.estado)) >= 0 && String(p.inscricao) === d.inscricao &&
      String(p.tipo) === d.tipo && String(p.subtipo) === d.subtipo && !d.ref);
    if (repetido) throw new Error('Já existe um pedido igual em andamento (' + repetido.id + ').');
    const agora = new Date();
    const dia = Utilities.formatDate(agora, 'America/Fortaleza', 'yyyyMMdd');
    // 1.2.2 (30/11/2026, decisão do titular): mesma inscrição já pedida hoje -> avisa e deixa a estagiária decidir.
    const hojeMesma = d.ref ? [] : todos.filter((p) => String(p.id).indexOf('P-' + dia + '-') === 0 && String(p.inscricao) === d.inscricao);
    if (hojeMesma.length && !(dados && dados.confirmarRepeticao === true)) {
      const ve = usuario.papel === 'administrador' || usuario.papel === 'autorizador';
      throw new Error('REPETIDO_HOJE:' + JSON.stringify(hojeMesma.map((p) => ({ id: String(p.id), estado: String(p.estado),
        tipo: String(p.tipo), visivel: ve || normalizarConta_(p.solicitante) === usuario.chave }))));
    }
    const doDia = todos.filter((p) => String(p.id).indexOf('P-' + dia + '-') === 0).length;
    const id = 'P-' + dia + '-' + ('00' + (doDia + 1)).slice(-3);
    const pasta = DriveApp.getFolderById(PASTA_PEDIDOS_ID).createFolder(id + ' insc ' + d.inscricao);
    pasta.createFile('pedido.json', JSON.stringify({ id, criado_em: agora.toISOString(), solicitante: usuario.email,
      inscricao: d.inscricao, tipo: d.tipo, subtipo: d.subtipo, escopo: d.escopo.split(','), observacao: d.observacao,
      ref_pedido: d.ref }, null, 2), MimeType.PLAIN_TEXT);
    aba_('Pedidos').appendRow([id, agora, usuario.email, "'" + d.inscricao, d.tipo, d.subtipo, celula_(d.observacao),
      'RECEBIDO', 0, agora, '', pasta.getId(), '', '', d.ref, '', 0, '', '', d.escopo, '']);
    evento_(usuario.email, id, d.ref ? 'pediu_ajuste' : 'criou_pedido', d.tipo + (d.subtipo ? '/' + d.subtipo : '') +
      ' insc ' + d.inscricao + ' escopo ' + d.escopo);
    if (hojeMesma.length) evento_(usuario.email, id, 'confirmou_repeticao', 'já pedida hoje: ' + hojeMesma.map((p) => p.id).join(', '));
    return listarPedidos();
  } finally {
    trava.releaseLock();
  }
}

function meuPedido_(usuario, id) {
  const p = visiveis_(usuario).find((x) => String(x.id) === String(id));
  if (!p) throw new Error('Pedido não encontrado.');
  return p;
}

function abrirTexto(id, qual) {
  const usuario = usuario_();
  const p = meuPedido_(usuario, id);
  const arquivo = qual === 'cruzamento' ? p.cruzamento_id : p.minuta_id;
  if (!arquivo) throw new Error('Este pedido ainda não tem ' + (qual === 'cruzamento' ? 'cruzamento' : 'minuta') + '.');
  const texto = DriveApp.getFileById(String(arquivo)).getBlob().getDataAsString('UTF-8').slice(0, TETO_TEXTO);
  evento_(usuario.email, p.id, qual === 'cruzamento' ? 'abriu_cruzamento' : 'abriu_minuta', '');
  return { id: String(p.id), qual: qual === 'cruzamento' ? 'cruzamento' : 'minuta', texto };
}

function registrarAcao(id, acao) {
  const usuario = usuario_();
  if (ACOES_REGISTRAVEIS.indexOf(String(acao)) < 0) throw new Error('Ação desconhecida.');
  const p = meuPedido_(usuario, id);
  evento_(usuario.email, p.id, String(acao), '');
  return true;
}

function pedirAjuste(id, texto) {
  const usuario = usuario_();
  const p = meuPedido_(usuario, id);
  const pedido = String(texto || '').trim();
  if (pedido.length < 5) throw new Error('Descreva o ajuste em uma frase.');
  return criarPedido({ inscricao: p.inscricao, tipo: p.tipo, subtipo: p.subtipo, observacao: pedido,
    escopo: String(p.escopo || 'executadas'), ref: String(p.id) });
}

// ---------------------------------------------------------------- aceite (1.2.0)

function arquivoDaPasta_(pastaId, nome) {
  if (!pastaId) return null;
  const it = DriveApp.getFolderById(String(pastaId)).getFilesByName(nome);
  return it.hasNext() ? it.next() : null;
}

function lerJson_(pastaId, nome) {
  const arq = arquivoDaPasta_(pastaId, nome);
  return arq ? JSON.parse(arq.getBlob().getDataAsString('UTF-8')) : null;
}

// Opcoes estruturadas gravadas pela analise (motor-acordos, scripts/opcoes.mjs) e o aceite ja registrado.
function opcoesDoPedido(id) {
  const usuario = usuario_();
  const p = meuPedido_(usuario, id);
  if (String(p.tipo) !== 'proposta') throw new Error('Aceite só existe em pedido de proposta de acordo.');
  if (String(p.estado) !== 'PRONTO') throw new Error('A análise ainda não está pronta.');
  const opcoes = lerJson_(p.pasta_id, 'opcoes.json');
  if (!opcoes) throw new Error('Esta análise não trouxe as opções estruturadas. Peça um ajuste para refazer a proposta.');
  if (!opcoes.pronta || !(opcoes.blocos || []).length) {
    throw new Error('A proposta tem pendência para o Procurador decidir; o aceite fica bloqueado até lá.');
  }
  return { id: String(p.id), blocos: opcoes.blocos, aceite: lerJson_(p.pasta_id, 'aceite.json'), hoje: hoje_() };
}

function hoje_() {
  return Utilities.formatDate(new Date(), 'America/Fortaleza', 'yyyy-MM-dd');
}

function somarDias_(iso, dias) {
  const d = new Date(iso + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + dias);
  return d.toISOString().slice(0, 10);
}

function brl_(centavos) {
  const s = (Math.round(Number(centavos) || 0) / 100).toFixed(2).split('.');
  return 'R$ ' + s[0].replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ',' + s[1];
}

// escolhas: [{ indice, opcao }] — uma opcao por execucao; vencimento: data da 1a parcela (aaaa-mm-dd).
function registrarAceite(id, escolhas, vencimento) {
  const usuario = usuario_();
  const p = meuPedido_(usuario, id);
  const base = opcoesDoPedido(id);
  const venc = String(vencimento || '');
  if (!/^\d{4}-\d{2}-\d{2}$/.test(venc)) throw new Error('Informe a data da 1ª parcela.');
  if (venc < base.hoje) throw new Error('A 1ª parcela não pode vencer antes de hoje.');
  if (venc > somarDias_(base.hoje, PRAZO_MAX_VENCIMENTO_DIAS)) {
    throw new Error('A 1ª parcela precisa vencer em até ' + PRAZO_MAX_VENCIMENTO_DIAS + ' dias.');
  }
  const lista = Array.isArray(escolhas) ? escolhas : [];
  const escolhidas = base.blocos.map((b) => {
    const e = lista.find((x) => Number(x.indice) === Number(b.indice));
    if (!e) throw new Error('Escolha a opção aceita para a execução ' + b.processo + '.');
    const o = (b.opcoes || []).find((x) => x.id === String(e.opcao));
    if (!o) throw new Error('Opção desconhecida para a execução ' + b.processo + '.');
    return { indice: b.indice, processo: b.processo, exercicios: b.exercicios, opcao: o };
  });
  // O Gerador tem uma condicao de pagamento por acordo: execucoes juntas precisam do mesmo meio e numero de parcelas.
  const ref = escolhidas[0].opcao;
  if (escolhidas.some((x) => x.opcao.meio !== ref.meio || x.opcao.parcelas !== ref.parcelas)) {
    throw new Error('As execuções precisam da mesma forma de pagamento (mesmo meio e mesmo número de parcelas) para um só acordo. Fale com o Procurador.');
  }
  const total = escolhidas.reduce((s, x) => s + x.opcao.total_com_taxas, 0);
  const resumo = ref.rotulo + ' · 1ª parcela em ' + venc.split('-').reverse().join('/') + ' · total ' + brl_(total);
  const aceite = { versao: 1, pedido: String(p.id), inscricao: String(p.inscricao), registrado_por: usuario.email,
    registrado_em: new Date().toISOString(), vencimento: venc, escolhas: escolhidas, resumo };
  const conteudo = JSON.stringify(aceite, null, 2);
  const trava = LockService.getScriptLock();
  trava.waitLock(20000);
  try {
    garantirCabecalho_();
    const arq = arquivoDaPasta_(p.pasta_id, 'aceite.json');
    if (arq) arq.setContent(conteudo);
    else DriveApp.getFolderById(String(p.pasta_id)).createFile('aceite.json', conteudo, MimeType.PLAIN_TEXT);
    aba_('Pedidos').getRange(p.linha, COLUNAS.indexOf('aceite') + 1).setValue(celula_(resumo));
    evento_(usuario.email, p.id, 'registrou_aceite', resumo);
  } finally {
    trava.releaseLock();
  }
  return listarPedidos();
}
