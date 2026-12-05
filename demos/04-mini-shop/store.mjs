export const products=Object.freeze([
  Object.freeze({id:'bag',name:'Шопер «Лён»',detail:'Хлопок · 38 × 42 см',price:990,icon:'👜',tone:'peach'}),
  Object.freeze({id:'mug',name:'Кружка «Утро»',detail:'Керамика · 350 мл',price:790,icon:'☕',tone:'cream'}),
  Object.freeze({id:'book',name:'Блокнот «Планы»',detail:'A5 · 96 листов',price:490,icon:'📒',tone:'mint'}),
  Object.freeze({id:'bottle',name:'Бутылка «Ритм»',detail:'500 мл · сталь',price:1290,icon:'🧴',tone:'lavender'}),
]);
const get=id=>products.find(x=>x.id===id);
export function cartLines(cart={}) {
  return Object.entries(cart ?? {}).flatMap(([id,qty])=>{
    const p=get(id);
    return p && Number.isInteger(qty) && qty>=1 && qty<=9 ? [{...p,qty,lineTotal:p.price*qty}] : [];
  });
}
export function changeQty(cart,id,delta) {
  const clean=Object.fromEntries(cartLines(cart).map(x=>[x.id,x.qty]));
  if(!get(id) || ![1,-1].includes(delta)) return clean;
  const qty=Math.max(0,Math.min(9,(clean[id]??0)+delta));
  if(qty) clean[id]=qty; else delete clean[id];
  return clean;
}
export function summarize(cart) {
  return cartLines(cart).reduce((a,p)=>({count:a.count+p.qty,total:a.total+p.lineTotal}),{count:0,total:0});
}
export function checkout(cart,id) {
  const lines=cartLines(cart);
  if(!lines.length) throw Error('Корзина пуста');
  if(typeof id!=='string' || !/^DEMO-[A-Z0-9]{6,12}$/.test(id)) throw Error('Некорректный номер заказа');
  return {id,status:'accepted',lines:lines.map(({id,name,price,qty})=>({id,name,price,qty})),total:summarize(cart).total};
}
export function advance(order) {
  if(!order || !['accepted','packing','ready'].includes(order.status)) throw Error('Заказ не найден');
  return {...order,status:({accepted:'packing',packing:'ready',ready:'ready'})[order.status]};
}
