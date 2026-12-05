import {products,cartLines,changeQty,summarize,checkout,advance} from './store.mjs';
const panel=document.querySelector('#panel');
const announce=document.querySelector('#announce');
const tabs=[...document.querySelectorAll('[data-tab]')];
const names={catalog:'Каталог',cart:'Корзина',order:'Заказ'};
const statusLabels={accepted:'Принят',packing:'Собирается',ready:'Готов к выдаче'};
const money=n=>new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:0}).format(n);
let saved;
try { saved=JSON.parse(localStorage.getItem('quiet-shop-v1')); } catch {}
let cart=changeQty(saved?.cart,null,0), order=saved?.order, active='catalog';
if(!order || !/^DEMO-[A-Z0-9]{6,12}$/.test(order.id) || !Object.hasOwn(statusLabels,order.status) || !Number.isSafeInteger(order.total)) order=null;
try { window.Telegram?.WebApp?.ready(); window.Telegram?.WebApp?.expand(); } catch {}
function persist(){try{localStorage.setItem('quiet-shop-v1',JSON.stringify({cart,order}));}catch{}}
function render(){
  const {count,total}=summarize(cart);
  document.querySelector('#badge').textContent=count;
  for (const b of tabs)b.setAttribute('aria-pressed',String(b.dataset.tab===active));
  panel.setAttribute('aria-label',names[active]);
  if(active==='catalog') panel.innerHTML='<h2>Выберите что-нибудь для себя</h2><div class="grid">'+
    products.map(p=>`<article class="card"><div class="art ${p.tone}" aria-hidden="true">${p.icon}</div><div class="cardcopy"><h3>${p.name}</h3><p>${p.detail}</p><div class="buy"><strong>${money(p.price)}</strong><button type="button" data-action="add" data-id="${p.id}" aria-label="Добавить: ${p.name}">+</button></div></div></article>`).join('')+'</div>';
  if(active==='cart') panel.innerHTML='<h2>Ваша корзина</h2>'+(!count?'<div class="empty">Корзина пока пуста.<br><button data-action="browse">К товарам</button></div>':
    cartLines(cart).map(p=>`<article class="row"><div><h3>${p.name}</h3><p>${money(p.lineTotal)}</p></div><div class="qty"><button data-action="remove" data-id="${p.id}" aria-label="Убрать: ${p.name}">−</button><span>${p.qty}</span><button data-action="add" data-id="${p.id}" aria-label="Добавить: ${p.name}">+</button></div></article>`).join('')+
    `<div class="total"><strong>Итого</strong><strong>${money(total)}</strong></div><button class="primary" data-action="checkout">Оформить тестовый заказ</button>`);
  if(active==='order') panel.innerHTML='<h2>Тестовый заказ</h2>'+(!order?'<div class="empty">Оформите заказ из корзины, чтобы увидеть его статус.</div>':
    `<article class="order"><div class="eyebrow">${order.id}</div><h3>${statusLabels[order.status]}</h3><p>Сумма: ${money(order.total)} · платежа не было</p><ol>${Object.keys(statusLabels).map((s,i)=>`<li class="${i<=Object.keys(statusLabels).indexOf(order.status)?'done':''}">${statusLabels[s]}</li>`).join('')}</ol>${order.status==='ready'?'':'<button class="primary" data-action="advance">Симулировать следующий этап</button>'}</article>`);
}
document.querySelector('.tabs').addEventListener('click',e=>{
  const b=e.target.closest('[data-tab]');
  if(b){active=b.dataset.tab;render();}
});
panel.addEventListener('click',e=>{
  const b=e.target.closest('[data-action]');
  if(!b)return;
  const a=b.dataset.action, id=b.dataset.id;
  if(a==='add'||a==='remove'){
    cart=changeQty(cart,id,a==='add'?1:-1);
    announce.textContent=`Позиций в корзине: ${summarize(cart).count}`;
  }
  if(a==='browse')active='catalog';
  if(a==='checkout'){
    const suffix=Array.from(crypto.getRandomValues(new Uint8Array(4)),x=>x.toString(16).padStart(2,'0')).join('').toUpperCase();
    order=checkout(cart,'DEMO-'+suffix);cart={};active='order';
    announce.textContent='Создан тестовый заказ';
  }
  if(a==='advance'){order=advance(order);announce.textContent=`Статус: ${statusLabels[order.status]}`;}
  persist();render();
  if(a==='add'||a==='remove'){
    const next=panel.querySelector(`[data-action="${a}"][data-id="${id}"]`);
    if(next)next.focus(); else tabs.find(x=>x.dataset.tab===active)?.focus();
  }
});
render();
