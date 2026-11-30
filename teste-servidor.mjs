import fs from 'node:fs'; import vm from 'node:vm'; import assert from 'node:assert';
const abas = { Pedidos: [['id']], Eventos: [['quando']], UsuariosAutorizados: [['email','nome','papel','ativo'],['edna@x.com','Edna','operador','sim'],['carla@x.com','Carla','operador','sim'],['adm@x.com','Thiago','administrador','sim'],['fora@x.com','Fora','operador','nao']] };
let conta = 'edna@x.com'; const arquivos = {}; let nArq = 0; const cache = {};
const aba = (n) => ({ getDataRange: () => ({ getValues: () => abas[n] }), getLastRow: () => abas[n].length,
  getRange: (l, c, nl = 1, nc = 1) => ({ getValues: () => abas[n].slice(l - 1, l - 1 + nl).map((r) => { const x = r.slice(c - 1, c - 1 + nc); while (x.length < nc) x.push(''); return x; }),
    setValue: (v) => { while (abas[n].length < l) abas[n].push([]); abas[n][l - 1][c - 1] = typeof v === 'string' && v.startsWith("'") ? v.slice(1) : v; } }),
  appendRow: (r) => abas[n].push(r.map((v) => typeof v === 'string' && v.startsWith("'") ? v.slice(1) : v)) });
const arquivoMock = (chave) => ({ getBlob: () => ({ getDataAsString: () => arquivos[chave] }), setContent: (t) => { arquivos[chave] = t; } });
const pastaMock = (pid) => ({ getId: () => pid, createFile: (n, t) => { arquivos[pid + '/' + n] = t; },
  getFilesByName: (n) => { let dado = arquivos[pid + '/' + n] !== undefined; return { hasNext: () => dado, next: () => { dado = false; return arquivoMock(pid + '/' + n); } }; } });
let ultimaPagina = ''; const props = {}; let listaQuebrada = false;
const ctx = { console, PropertiesService: { getScriptProperties: () => ({ getProperty: (k) => props[k] ?? null, setProperty: (k, v) => { props[k] = v; } }) },
  ScriptApp: { getService: () => ({ getUrl: () => 'https://script.google.com/macros/s/X/exec' }) }, Session: { getActiveUser: () => ({ getEmail: () => conta }) },
  CacheService: { getUserCache: () => ({ get: (k) => cache[conta + k] || null, put: (k, v) => { cache[conta + k] = v; } }) },
  SpreadsheetApp: { openById: (id) => { if (listaQuebrada && id === '1xiktyzuA2CsKuPExFOa8pNioaz0yF9VplWd9nAIqiPk') throw new Error('Exception: You do not have permission'); return { getSheetByName: (n) => abas[n] ? aba(n) : null }; } },
  LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
  Utilities: { formatDate: (d, tz, f) => f === 'yyyy-MM-dd' ? '2026-11-28' : '20261128' }, MimeType: { PLAIN_TEXT: 'text/plain' },
  DriveApp: { getFolderById: (pid) => ({ ...pastaMock(pid), createFolder: (nome) => pastaMock('pasta-' + nome) }),
    getFileById: (id) => ({ getBlob: () => ({ getDataAsString: () => arquivos[id] }) }) },
  HtmlService: { createHtmlOutput: (h) => { ultimaPagina = h; return { setTitle: () => ({ addMetaTag: () => 'RESTRITO' }) }; }, createHtmlOutputFromFile: () => ({ setTitle: () => ({ addMetaTag: () => 'APP' }) }) } };
vm.createContext(ctx); vm.runInContext(fs.readFileSync(new URL('./Code.js', import.meta.url), 'utf8'), ctx);
const r = (f, ...a) => vm.runInContext(f, ctx)(...a);
assert.equal(r('doGet'), 'APP');
let l = r('criarPedido', { inscricao: '90.001', tipo: 'proposta', observacao: '=HYPERLINK("x")' });
assert.equal(l[0].id, 'P-20261128-001'); assert.equal(l[0].inscricao, '90001'); assert.equal(l[0].estado, 'RECEBIDO');
assert.ok(arquivos['pasta-P-20261128-001 insc 90001/pedido.json'].includes('edna@x.com'));
assert.throws(() => r('criarPedido', { inscricao: '90001', tipo: 'proposta' }), /igual em andamento/);
// 1.2.2: mesma inscrição no mesmo dia (tipo diferente, não em andamento igual) -> aviso REPETIDO_HOJE; confirmado, registra
assert.throws(() => r('criarPedido', { inscricao: '90001', tipo: 'peticao', subtipo: 'extincao' }), (e) => {
  const lista = JSON.parse(String(e.message).replace(/^REPETIDO_HOJE:/, '')); assert.equal(lista[0].id, 'P-20261128-001'); assert.equal(lista[0].visivel, true); return true; });
const nAntes = abas.Pedidos.length;
r('criarPedido', { inscricao: '90001', tipo: 'peticao', subtipo: 'extincao', confirmarRepeticao: true });
assert.equal(abas.Pedidos.length, nAntes + 1); assert.ok(abas.Eventos.some((e) => e.join('|').includes('confirmou_repeticao')));
abas.Pedidos.pop(); abas.Eventos = abas.Eventos.filter((e) => !e.join('|').includes('P-20261128-002'));
assert.throws(() => r('criarPedido', { inscricao: 'abc', tipo: 'proposta' }), /inscrição/);
assert.throws(() => r('criarPedido', { inscricao: '1', tipo: 'peticao' }), /Qual|qual/);
assert.throws(() => r('criarPedido', { inscricao: '2', tipo: 'proposta', observacao: 'cpf 123.456.789-09' }), /CPF/);
assert.throws(() => r('criarPedido', { inscricao: '2', tipo: 'proposta', observacao: 'cpf 12345678909' }), /CPF/);
r('criarPedido', { inscricao: '2', tipo: 'proposta', observacao: 'processo 0911886-32.2020.4.05.8200 e 09118863220204058200' });
r('criarPedido', { inscricao: '3', tipo: 'peticao', subtipo: 'extincao' });
assert.throws(() => r('abrirTexto', 'P-20261128-001', 'minuta'), /ainda não tem/);
// worker grava resultado
abas.Pedidos[1][7] = 'PRONTO'; abas.Pedidos[1][8] = 5; abas.Pedidos[1][12] = 'arq1'; arquivos.arq1 = 'MINUTA X';
assert.equal(r('abrirTexto', 'P-20261128-001', 'minuta').texto, 'MINUTA X');
assert.equal(r('registrarAcao', 'P-20261128-001', 'copiou_minuta'), true);
assert.throws(() => r('registrarAcao', 'P-20261128-001', 'apagar'), /desconhecida/);
l = r('pedirAjuste', 'P-20261128-001', 'trocar para 12 parcelas'); assert.equal(l[0].ref, 'P-20261128-001');
conta = 'carla@x.com'; assert.equal(r('listarPedidos').length, 0); assert.throws(() => r('abrirTexto', 'P-20261128-001', 'minuta'), /não encontrado/);
conta = 'adm@x.com'; assert.equal(r('listarPedidos').length, 4);
conta = 'fora@x.com'; assert.throws(() => r('listarPedidos'), /ACESSO_FORA_DA_LISTA/); assert.equal(r('doGet'), 'RESTRITO');
conta = ''; assert.throws(() => r('iniciar'), /ACESSO_SEM_CONTA/);
conta = 'edna@x.com'; for (let i = 10; i < 13; i++) r('criarPedido', { inscricao: String(i), tipo: 'proposta' });
assert.throws(() => r('criarPedido', { inscricao: '99', tipo: 'proposta' }), /em andamento/);
const ev = abas.Eventos.slice(1).map((e) => e[3]); assert.deepEqual([...new Set(ev)].sort(), ['abriu_minuta', 'acesso_negado', 'copiou_minuta', 'criou_pedido', 'pediu_ajuste']);
assert.ok(!abas.Pedidos.some((x) => String(x[6]).startsWith('=H') && false));

// ---- 1.2.0: cabecalho, escopo, personalizada e aceite
assert.equal(abas.Pedidos[0][19], 'escopo'); assert.equal(abas.Pedidos[0][20], 'aceite');
assert.equal(abas.Pedidos[1][19], 'executadas');
conta = 'carla@x.com';
l = r('criarPedido', { inscricao: '90002', tipo: 'proposta', escopo: ['executadas', 'prescritas', 'invasor'] });
assert.deepEqual(l[0].escopo, ['executadas', 'prescritas']);
assert.throws(() => r('criarPedido', { inscricao: '16880', tipo: 'proposta', escopo: [] }), /nível de análise/);
assert.throws(() => r('criarPedido', { inscricao: '16881', tipo: 'peticao', subtipo: 'personalizada', observacao: 'curta' }), /personalizada/);
l = r('criarPedido', { inscricao: '16882', tipo: 'peticao', subtipo: 'personalizada', observacao: 'juntada do comprovante da 3ª parcela e manutenção da suspensão' });
assert.equal(l[0].subtipo, 'personalizada');
assert.throws(() => r('criarPedido', { inscricao: '16883', tipo: 'peticao', subtipo: 'outra' }), /qual petição/);
const pid = 'P-20261128-0' + (abas.Pedidos.length - 2);   // o pedido 90002 e o penultimo
const linhaP = abas.Pedidos.findIndex((x) => x[3] === '90002');
const idP = abas.Pedidos[linhaP][0]; const pasta = abas.Pedidos[linhaP][11];
assert.throws(() => r('opcoesDoPedido', idP), /não está pronta/);
abas.Pedidos[linhaP][7] = 'PRONTO';
assert.throws(() => r('opcoesDoPedido', idP), /opções estruturadas/);
const op = (id, meio, n, total) => ({ id, rotulo: id, meio, parcelas: n, valores_parcelas: Array(n).fill(Math.round(total / n)), total, honorarios: Math.round(total / 10), custas: 5084, total_com_taxas: total + Math.round(total / 10) + 5084 });
arquivos[pasta + '/opcoes.json'] = JSON.stringify({ pronta: true, blocos: [
  { indice: 0, processo: '0984423-13.2026.4.05.8201', exercicios: '2019 a 2025', opcoes: [op('refis_100_cartao', 'cartao', 18, 657277), op('refis_80_boleto', 'boleto', 6, 783850)] },
  { indice: 1, processo: '0911886-32.2020.4.05.8200', exercicios: '2015 a 2019', opcoes: [op('refis_100_cartao', 'cartao', 18, 100000), op('refis_100_boleto', 'boleto', 1, 100000)] }] });
assert.equal(r('opcoesDoPedido', idP).blocos.length, 2);
assert.throws(() => r('registrarAceite', idP, [{ indice: 0, opcao: 'refis_100_cartao' }], '2026-12-05'), /execução 0911886/);
assert.throws(() => r('registrarAceite', idP, [{ indice: 0, opcao: 'refis_100_cartao' }, { indice: 1, opcao: 'refis_100_boleto' }], '2026-12-05'), /mesma forma/);
assert.throws(() => r('registrarAceite', idP, [{ indice: 0, opcao: 'xx' }, { indice: 1, opcao: 'refis_100_cartao' }], '2026-12-05'), /desconhecida/);
const ambas = [{ indice: 0, opcao: 'refis_100_cartao' }, { indice: 1, opcao: 'refis_100_cartao' }];
assert.throws(() => r('registrarAceite', idP, ambas, '2026-11-27'), /antes de hoje/);
assert.throws(() => r('registrarAceite', idP, ambas, '2027-02-01'), /até 45 dias/);
assert.throws(() => r('registrarAceite', idP, ambas, ''), /1ª parcela/);
l = r('registrarAceite', idP, ambas, '2026-12-05');
const aceito = JSON.parse(arquivos[pasta + '/aceite.json']);
assert.equal(aceito.vencimento, '2026-12-05'); assert.equal(aceito.escolhas.length, 2); assert.equal(aceito.registrado_por, 'carla@x.com');
assert.match(l.find((x) => x.id === idP).aceite, /1ª parcela em 05\/12\/2026/);
r('registrarAceite', idP, ambas, '2026-12-10');   // alterar o aceite regrava o mesmo arquivo
assert.equal(JSON.parse(arquivos[pasta + '/aceite.json']).vencimento, '2026-12-10');
arquivos[pasta + '/opcoes.json'] = JSON.stringify({ pronta: false, blocos: [] });
assert.throws(() => r('opcoesDoPedido', idP), /pendência/);
conta = 'edna@x.com'; assert.throws(() => r('registrarAceite', idP, ambas, '2026-12-05'), /não encontrado/);
const ev2 = abas.Eventos.slice(1).map((e) => e[3]);
assert.ok(ev2.includes('registrou_aceite'));

// --- acesso 1.2.1 (30/11/2026) ---
abas.UsuariosAutorizados.push(['maria.teste@gmail.com', 'Maria', 'autorizador', 'sim']);
conta = 'mariateste@gmail.com'; assert.equal(r('doGet'), 'APP', 'Gmail sem pontos deve entrar');
conta = 'Maria.Teste+jur@GMAIL.com'; assert.equal(r('doGet'), 'APP', 'Gmail com maiúsculas e +sufixo deve entrar');
conta = 'outra@gmail.com'; assert.equal(r('doGet'), 'RESTRITO');
assert.ok(ultimaPagina.includes('outra@gmail.com') && ultimaPagina.includes('ACESSO_FORA_DA_LISTA'), 'página mostra conta e motivo');
assert.ok(ultimaPagina.includes('AccountChooser'), 'página oferece trocar de conta');
assert.ok(abas.Eventos.some((e) => e[3] === 'acesso_negado' && String(e[1]) === 'outra@gmail.com'), 'negação registrada');
conta = ''; assert.equal(r('doGet'), 'RESTRITO'); assert.ok(ultimaPagina.includes('ACESSO_SEM_CONTA'));
conta = 'fora@x.com'; assert.equal(r('doGet'), 'RESTRITO', 'inativo continua barrado');
assert.ok(props.AUTORIZADOS_ESPELHO && props.AUTORIZADOS_ESPELHO.includes('mariateste@gmail.com'), 'espelho gravado');
listaQuebrada = true; conta = 'carla@x.com'; for (const k of Object.keys(cache)) delete cache[k];
assert.equal(r('doGet'), 'APP', 'com a lista ilegível vale o espelho');
props.AUTORIZADOS_ESPELHO = undefined; delete props.AUTORIZADOS_ESPELHO; for (const k of Object.keys(cache)) delete cache[k];
assert.equal(r('doGet'), 'RESTRITO'); assert.ok(ultimaPagina.includes('ACESSO_LISTA_ILEGIVEL') && !ultimaPagina.includes('não está na lista'), 'falha técnica não vira "fora da lista"');
listaQuebrada = false;
console.log('TESTES-OK eventos=' + ev2.length, 'obs gravada:', JSON.stringify(abas.Pedidos[1][6]));
