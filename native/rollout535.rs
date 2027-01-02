// Research vertical slice: complete owned continuation for preflighted bounded resource-zone states with ordered mixed energy attachments.
// No cross-language callbacks, no hidden randomness: consume supplied Python choice tape.
use std::slice;
const MAX_TURNS:i32=30;
const MAX_WORDS:i32=2048;
const LEGACY_RESOURCE_WIDTH:usize=8;
const MAX_RESOURCE_WIDTH:usize=9;
#[derive(Clone)] struct Attack {cost:i32,required:[i32;8],damage:i32,coin:i32,flips:i32,per_passive:i32,typed_energy:i32,per_head:i32,add:i32,metric:i32,threshold:i32,multiplier:i32,replace:i32,discard_mode:i32,discard_n:i32,discard_type:i32,heal:i32,draw_self:i32,draw_foe:i32,recoil:i32,recoil_on_ko:i32,attach:i32,attach_type:i32,attach_required:i32,deck_discard:i32,until_tails:i32,search:i32,movement:i32,allocation_slots:i32,allocation_type:i32,sleep_rule:i32,group_delta:Vec<i32>,hand_mask:i32,hand_multiplier:i32,entry_required:i32,gift_slots:i32,gift_kind:i32,gift_required:i32,random_rolls:i32,random_unit:i32,random_bench:i32,remove_hand:i32}
#[derive(Clone)] struct Card {hp:i32,points:i32,retreat:i32,element:i32,second_type:i32,weakness:i32,kind:i32,stage:i32,name:i32,parent:i32,switch_stage:i32,damaged:i32,retreat_discount:i32,passive:i32,stadium_flips:i32,stadium_cap:i32,stadium_draw:i32,end_floor:i32,end_heal:i32,plaza:i32,training:i32,is_ex:i32,mart:i32,heal:i32,heal_mode:i32,heal_type:i32,heal_stage:i32,heal_group:i32,tool:[i32;14],pikachu:i32,search_mask:i32,mobility_names:i32,ability_rule:[i32;6],grant_mask:i32,grant_kind:i32,grant_n:i32,virtual_entry:i32,generated_id:i32,hand_mask:i32,transfer_mask:i32,transfer_kind:i32,field_stage:i32,field_bonus:i32,op_param:i32,skip_parent:i32,filtered_mask:i32,filter_bit:i32,filter_n:i32,filter_mode:i32,attacks:Vec<Attack>}
#[derive(Clone,PartialEq,Eq)] struct Mon {card:usize,damage:i32,energy:Vec<i32>,entered:i32,active_at:i32,evolved:i32,ability_turn:i32,sleep:i32,tool:Option<usize>,stack:Vec<usize>,field_stage:i32,field_bonus:i32}
struct Player {zone:i32,zones:[i32;3],zone_count:usize,zone_now:i32,zone_next:i32,points:i32,turns:i32,used:i32,retreated:i32,available:i32,discard_energy:[i32;MAX_RESOURCE_WIDTH],supporter:i32,discount:i32,stadium_used:i32,draw_mask:i32,items:Vec<usize>,tools:Vec<usize>,deck:Vec<usize>,hand:Vec<usize>,discard:Vec<usize>,active:Option<Mon>,bench:Vec<Mon>}
struct State {resource_width:usize,turn:i32,current:usize,first:usize,winner:i32,finished:bool,consumed:usize,coins:usize,stadium:Option<usize>,p:[Player;2]}
struct Read<'a>{s:&'a[i32],i:usize}
impl<'a> Read<'a>{
 fn get(&mut self)->Option<i32>{let v=*self.s.get(self.i)?;self.i+=1;Some(v)}
 fn range(&mut self,l:i32,h:i32)->Option<i32>{let v=self.get()?;if l<=v&&v<=h{Some(v)}else{None}}
 fn cards(&mut self,n:usize,cap:i32)->Option<Vec<usize>>{let count=self.range(0,cap)?;let mut x=Vec::with_capacity(count as usize);for _ in 0..count{x.push(self.range(0,n as i32-1)? as usize)}Some(x)}
 fn mon(&mut self,c:&[Card],turn:i32,field:(i32,i32),width:usize)->Option<Mon>{
  let card=self.range(0,c.len() as i32-1)? as usize;if c[card].kind!=0{return None;}
  let damage=self.range(0,550)?;let n=self.range(0,256)?;let mut energy=Vec::with_capacity(n as usize);for _ in 0..n{energy.push(self.range(0,width as i32-1)?);}let entered=self.range(-1,turn)?;let active_at=self.range(-1,turn)?;let evolved=self.range(-1,turn)?;let ability_turn=self.range(-1,turn-1)?;
  let sleep=self.range(0,2)?;let tool_id=self.range(-1,c.len() as i32-1)?;let tool=if tool_id<0{None}else{let id=tool_id as usize;if !is_tool(c[id].kind){return None;}Some(id)};
  let mon=Mon{card,damage,energy,entered,active_at,evolved,ability_turn,sleep,tool,stack:self.cards(c.len(),20)?,field_stage:field.0,field_bonus:field.1};if !valid_stack(&mon,c)||damage>=max_hp(&mon,c)||mon.sleep>0&&status_protection(&mon,c){return None;}Some(mon)
 }
 fn player(&mut self,c:&[Card],turn:i32,field:(i32,i32),width:usize)->Option<Player>{
  let zone=self.range(0,7)?;let points=self.range(0,2)?;let turns=self.range(0,30)?;let used=self.range(0,1)?;let retreated=self.range(0,1)?;let available=self.range(0,1)?;let zone_count=self.range(1,3)? as usize;let mut zones=[-1;3];let mut mask=0u8;
  for k in 0..3{let z=self.range(if k<zone_count{0}else{-1},if k<zone_count{7}else{-1})?;if z>=0{if mask&(1u8<<z)!=0{return None;}mask|=1u8<<z;}zones[k]=z;}
  let zone_now=self.range(-1,7)?;let zone_next=self.range(0,7)?;
  if zone!=zones[0]||!zones[..zone_count].contains(&zone_next)||zone_now>=0&&!zones[..zone_count].contains(&zone_now)||available!=(zone_now>=0) as i32{return None;}
  let mut discard_energy=[0;MAX_RESOURCE_WIDTH];for e in &mut discard_energy[..width]{*e=self.range(0,512)?;}if discard_energy.iter().sum::<i32>()>512{return None;}let supporter=self.range(0,1)?;let discount=self.range(0,40)?;let stadium_used=self.range(0,3)?;if stadium_used&2!=0&&!c.iter().any(|card|card.kind==86){return None;}let draw_mask=self.range(0,(1<<14)|(1<<15))?;if draw_mask&!((1<<14)|(1<<15))!=0{return None;}
  let deck=self.cards(c.len(),140)?;let hand=self.cards(c.len(),10)?;let discard=self.cards(c.len(),20)?;let items=self.cards(c.len(),140)?;let tools=self.cards(c.len(),20)?;if tools.iter().any(|&id|!is_tool(c[id].kind)){return None;}
  if hand.len()>10 || self.range(1,1)?!=1{return None;}
  let active=Some(self.mon(c,turn,field,width)?);let count=self.range(0,3)?;let mut bench=Vec::new();
  for _ in 0..count{let m=self.mon(c,turn,field,width)?;if m.sleep!=0{return None;}bench.push(m)}
  let skipped=active.iter().chain(bench.iter()).filter(|m|c[m.card].stage==2&&m.stack.len()==1).count();
  if skipped>items.iter().filter(|&&id|c[id].kind==84).count(){return None;}
  let virtual_n=deck.iter().chain(hand.iter()).chain(items.iter()).filter(|&&id|c[id].virtual_entry==1).count();
  if virtual_n>4*turns as usize||discard.iter().any(|&id|c[id].virtual_entry==1){return None;}
  if deck.len()+hand.len()+discard.len()+items.len()+tools.len()+1+bench.len()+active.as_ref()?.stack.len()+active.iter().chain(bench.iter()).filter(|m|m.tool.is_some()).count()+bench.iter().map(|m|m.stack.len()).sum::<usize>()-virtual_n>20{return None;}
  Some(Player{zone,zones,zone_count,zone_now,zone_next,points,turns,used,retreated,available,discard_energy,supporter,discount,stadium_used,draw_mask,items,tools,deck,hand,discard,active,bench})
 }
}
fn valid_stack(m:&Mon,c:&[Card])->bool{
 let current=&c[m.card];let stage=current.stage as usize;
 if m.stack.len()==stage{
  return m.stack.iter().enumerate().all(|(i,&id)|c[id].kind==0&&c[id].stage==i as i32)
   &&m.stack.iter().zip(m.stack.iter().skip(1).chain(std::iter::once(&m.card))).all(|(&p,&child)|c[child].parent==c[p].name);
 }
 stage==2&&m.stack.len()==1&&c[m.stack[0]].kind==0&&c[m.stack[0]].stage==0&&current.skip_parent==c[m.stack[0]].name
}
fn advance_level(m:&mut Mon,id:usize,turn:i32){m.stack.push(m.card);m.card=id;m.evolved=turn;m.sleep=0;}
fn is_stadium(kind:i32)->bool{(14..=19).contains(&kind)||matches!(kind,79|86)}
fn field_profile(stadium:Option<&Card>)->(i32,i32){stadium.map_or((-1,0),|s|(s.field_stage,s.field_bonus))}
fn is_tool(kind:i32)->bool{(30..=47).contains(&kind)||matches!(kind,61|80)}
fn is_item(kind:i32)->bool{matches!(kind,2|3|6|7|8|11|12|20..=23|51..=55|60|70..=78|81|82|84)}
fn is_supporter(kind:i32)->bool{kind>0&&!is_tool(kind)&&!is_item(kind)&&!is_stadium(kind)}
fn trainer_priority(kind:i32)->i32{if kind==0{4}else if is_item(kind){3}else if is_stadium(kind){0}else if is_tool(kind){1}else{2}}
fn scoped_item_target(rule:&Card,p:&Player,c:&[Card])->Option<usize>{
 if !(0..=7).contains(&rule.op_param){return None;}
 let kind=rule.op_param;
 match rule.kind{
  81=>if p.discard_energy[kind as usize]>0&&p.active.as_ref().map_or(false,|m|has_type(&c[m.card],kind)){Some(0)}else{None},
  82=>p.bench.iter().position(|m|has_type(&c[m.card],kind)).map(|k|k+1),
  _=>None,
 }
}
fn recover_resource(p:&mut Player,kind:i32)->Option<()>{
 if !(0..=7).contains(&kind)||p.discard_energy[kind as usize]<=0{return None;}
 let m=p.active.as_mut()?;p.discard_energy[kind as usize]-=1;grant(m,kind,1);Some(())
}
fn remove_first_supporter(p:&mut Player,c:&[Card]){
 if let Some(k)=p.hand.iter().position(|&id|is_supporter(c[id].kind)){p.hand.remove(k);}
}
fn mon_row(m:&Mon,out:&mut Vec<i32>){out.extend([m.card as i32,m.damage,m.energy.len() as i32]);out.extend(&m.energy);out.extend([m.entered,m.active_at,m.evolved,m.ability_turn,m.sleep,m.tool.map_or(-1,|id|id as i32)]);list_row(&m.stack,out);}
fn list_row(x:&[usize],out:&mut Vec<i32>){out.push(x.len() as i32);out.extend(x.iter().map(|&v|v as i32));}
fn frame(s:&State,out:&mut Vec<i32>){
 let offset=out.len();out.push(0);
 out.extend([s.turn,s.current as i32,s.first as i32,s.winner,s.finished as i32,s.coins as i32,s.consumed as i32,s.stadium.map_or(-1,|id|id as i32)]);
 for p in &s.p {
  out.extend([p.zone,p.points,p.turns,p.used,p.retreated,p.available,p.zone_count as i32]);out.extend(p.zones);out.extend([p.zone_now,p.zone_next]);out.extend_from_slice(&p.discard_energy[..s.resource_width]);out.extend([p.supporter,p.discount,p.stadium_used,p.draw_mask]);
  list_row(&p.deck,out);list_row(&p.hand,out);list_row(&p.discard,out);list_row(&p.items,out);list_row(&p.tools,out);
  out.push(p.active.is_some() as i32);if let Some(m)=&p.active{mon_row(m,out)}
  out.push(p.bench.len() as i32);for m in &p.bench{mon_row(m,out)}
 }
 out[offset]=(out.len()-offset-1) as i32;
}
// Shared static Tool predicates, plus lifecycle hooks. Card ID is retained in state.
fn has_type(card:&Card,kind:i32)->bool{kind>=0&&(card.element==kind||card.second_type==kind)}
fn applies(stage:i32,kind:i32,card:&Card)->bool{(stage<0||stage==card.stage)&&(kind<0||has_type(card,kind))}
fn tool(m:&Mon,c:&[Card])->Option<[i32;14]>{m.tool.map(|id|c[id].tool)}
fn max_hp(m:&Mon,c:&[Card])->i32{let card=&c[m.card];card.hp+(if m.field_stage==card.stage{m.field_bonus}else{0})+tool(m,c).map_or(0,|t|if applies(t[1],t[2],card){t[0]}else{0})}
fn retreat_cost(m:&Mon,c:&[Card],discount:i32,stadium:Option<&Card>)->i32{
 let card=&c[m.card];let plaza=if has_type(card,4){stadium.map_or(0,|s|s.plaza)}else{0};
 let delta=tool(m,c).map_or(0,|t|if applies(t[8],t[9],card){t[7]}else{0});
 (card.retreat-discount-plaza-delta).max(0)
}
fn opposing_damage(a:&Mon,foe:&Mon,c:&[Card],mut damage:i32,stadium:Option<&Card>,weakness:bool,metal_scrum:bool)->i32{
 if !weakness&&foe.tool.map_or(false,|id|c[id].kind==80){return 0;}
 if weakness&&damage>0&&has_type(&c[a.card],c[foe.card].weakness){damage+=20;}
 if c[foe.card].passive==4&&c[a.card].is_ex==1{damage=0;}
 if c[foe.card].passive==3{damage=(damage-20).max(0);}
 if let Some(t)=tool(foe,c){if applies(t[4],t[5],&c[foe.card])&&retreat_cost(foe,c,0,stadium)>=t[6]{damage=(damage-t[3]).max(0);}}
 if metal_scrum&&has_type(&c[foe.card],7){damage=(damage-20).max(0);}
 damage
}
fn reaction_damage(foe:&Mon,c:&[Card],damage:i32)->i32{
 if damage<=0{return 0;}
 let bonus=match c[foe.card].passive{2=>30,6=>20,_=>0};
 bonus+tool(foe,c).map_or(0,|t|if damage>=t[11]{t[10]}else{0})
}
fn veil(m:&Mon,c:&[Card])->bool{m.tool.map_or(false,|id|c[id].kind==61)}
fn status_protection(m:&Mon,c:&[Card])->bool{c[m.card].passive==19||m.tool.map_or(false,|id|c[id].kind==38&&has_type(&c[m.card],7))}
fn condition_shield(m:&Mon,c:&[Card])->bool{veil(m,c)||status_protection(m,c)}
fn tool_hook(m:&Mon,c:&[Card],index:usize)->i32{tool(m,c).map_or(0,|t|t[index])}
// Preserve attachment order (retreat and RNG-indexed discards depend on it).
fn energy_len(m:&Mon)->i32{m.energy.len() as i32}
fn count_energy(m:&Mon,kind:i32)->i32{m.energy.iter().filter(|&&e|e==kind).count() as i32}
fn grant(m:&mut Mon,kind:i32,n:i32){m.energy.extend(std::iter::repeat(kind).take(n as usize));}
fn remove_type(m:&mut Mon,kind:i32,n:i32)->Option<()>{
 for _ in 0..n{let i=m.energy.iter().position(|&e|e==kind)?;m.energy.remove(i);}Some(())
}
fn take_type(m:&mut Mon,kind:i32)->i32{let n=m.energy.len();m.energy.retain(|&e|e!=kind);(n-m.energy.len()) as i32}
fn discard_units(discard:&mut [i32;MAX_RESOURCE_WIDTH],units:impl IntoIterator<Item=i32>){for e in units{discard[e as usize]+=1;}}
fn best_attack(m:&Mon,_zone:i32,c:&[Card])->Option<usize>{
 if m.sleep!=0{return None;}
 let mut best=None;let mut val=-1;let mut counts=[0;MAX_RESOURCE_WIDTH];for &e in &m.energy{counts[e as usize]+=1;}
 for (i,a) in c[m.card].attacks.iter().enumerate(){
  if energy_len(m)>=a.cost && a.required.iter().zip(counts.iter()).all(|(need,have)|need<=have) {
   let v=a.damage+15*(a.coin==1) as i32;
   if v>val {val=v;best=Some(i)}
  }
 }
 best
}
// Exact CPython randbelow for n <= 2^31: high bits, rejection, one 32-bit word per attempt.
// Public-state allocation ranking. Virtual grants never mutate the board or RNG.
// Integer ratios preserve the reference's ordering for these bounded integer inputs.
fn ranked_allocations(p:&Player,c:&[Card],kind:i32,slots:i32)->Vec<usize>{
 let mut extra=[0i32;3];let mut plan=Vec::with_capacity(slots as usize);
 for _ in 0..slots{
  let mut chosen=None;let mut best=(0i32,1i32,i32::MIN,i32::MIN);
  for (k,m) in p.bench.iter().enumerate(){
   let card=&c[m.card];if !has_type(card,kind){continue;}
   let mut counts=[0i32;MAX_RESOURCE_WIDTH];for &e in &m.energy{counts[e as usize]+=1;}
   counts[kind as usize]+=extra[k];let total=energy_len(m)+extra[k];
   let payable=card.attacks.iter().filter(|a|total>=a.cost&&a.required.iter().zip(&counts).all(|(need,have)|need<=have)).map(|a|a.damage).max().unwrap_or(0);
   counts[kind as usize]+=1;
   let mut score=(0i32,1i32);
   for a in &card.attacks{
    if a.damage<=payable||a.required.iter().enumerate().any(|(j,&need)|j!=kind as usize&&need>counts[j]){continue;}
    let rem=0.max(a.cost-total-1).max(a.required[kind as usize]-counts[kind as usize]);
    let v=(a.damage-payable,rem+1);
    if v.0*score.1>score.0*v.1{score=v;}
   }
   let key=(score.0,score.1,-total-1,max_hp(m,c)-m.damage);
   let comparison=key.0*best.1-best.0*key.1;
   if chosen.is_none()||comparison>0||comparison==0&&(key.2,key.3)>(best.2,best.3){chosen=Some(k);best=key;}
  }
  if let Some(k)=chosen{extra[k]+=1;plan.push(k);}else{break;}
 }
 plan
}
fn below(n:usize,tape:&[i32],pos:&mut usize)->Option<usize>{
 if n==0||n>i32::MAX as usize{return None;}
 let k=usize::BITS-n.leading_zeros();
 loop{let word=*tape.get(*pos)? as u32;*pos+=1;let v=(word>>(32-k)) as usize;if v<n{return Some(v);}}
}
fn shuffle(x:&mut [usize],tape:&[i32],pos:&mut usize)->Option<()>{
 for i in (1..x.len()).rev(){let j=below(i+1,tape,pos)?;x.swap(i,j);}Some(())
}
// Random physical slot selection: no extra shuffle, no RNG when no match.
fn random_slot(seq:&[usize],c:&[Card],matches:impl Fn(&Card)->bool,tape:&[i32],pos:&mut usize)->Option<Option<usize>>{
 let slots:Vec<_>=seq.iter().enumerate().filter(|(_,id)|matches(&c[**id])).map(|(j,_)|j).collect();
 if slots.is_empty(){Some(None)}else{Some(Some(slots[below(slots.len(),tape,pos)?]))}
}
fn filtered_search(rule:&Card,p:&mut Player,c:&[Card],tape:&[i32],pos:&mut usize)->Option<()>{
 let selected=|id:usize|c[id].filtered_mask&rule.filter_bit!=0;
 let mut found=0;
 if matches!(rule.filter_mode,3|4){
  let mut viewed=Vec::new();for _ in 0..rule.filter_n{if let Some(id)=p.deck.pop(){viewed.push(id);}else{break;}}
  let mut returned=0;
  for id in viewed{if selected(id)&&p.hand.len()<10{p.hand.push(id);}else{p.deck.push(id);returned+=1;}}
  if rule.filter_mode==3||returned>0{shuffle(&mut p.deck,tape,pos)?;}return Some(());
 }
 if rule.filter_mode==2{
  for _ in 0..rule.filter_n{
   if p.hand.len()>=10{break;}
   let Some(k)=random_slot(&p.deck,c,|card|card.filtered_mask&rule.filter_bit!=0,tape,pos)? else{break;};
   p.hand.push(p.deck.remove(k));
  }
 }else{
  let mut pool:Vec<usize>=p.deck.iter().copied().filter(|&id|selected(id)).collect();
  for _ in 0..rule.filter_n{
   if pool.is_empty()||p.hand.len()>=10{break;}
   let id=pool[below(pool.len(),tape,pos)?];
   // Match value removal of the first equal physical entry, not selected slot.
   let k=pool.iter().position(|&x|x==id)?;pool.remove(k);
   let k=p.deck.iter().position(|&x|x==id)?;p.hand.push(p.deck.remove(k));found+=1;
  }
 }
 if rule.filter_mode==1{
  for _ in 0..found{
   let k=p.hand.iter().enumerate().filter(|(_,id)|c[**id].kind==0).min_by_key(|(i,id)|(c[**id].stage,c[**id].hp,*i)).map(|(i,_)|i)?;
   p.deck.push(p.hand.remove(k));
  }
 }
 if rule.filter_mode!=0{shuffle(&mut p.deck,tape,pos)?;}Some(())
}
fn search_mask_for_trainer(kind:i32)->i32{match kind{48=>32,49=>64,50=>128,_=>0}}
fn draw(p:&mut Player,n:usize){for _ in 0..n{if p.hand.len()<10{if let Some(id)=p.deck.pop(){p.hand.push(id)}}}}
// Parameterized family: all voluntary and forced switches share one state transition.
fn switch_target(rule:&Card,opponent:&Player,c:&[Card])->Option<usize>{
 let active=opponent.active.as_ref()?;
 if rule.switch_stage==-2 || (rule.switch_stage>=0&&c[active.card].stage!=rule.switch_stage){return None;}
 let mut best=None;let mut score=(-1,i32::MIN);
 for (k,m) in opponent.bench.iter().enumerate(){
  if rule.damaged==1&&m.damage==0{continue;}
  let value=if rule.damaged==1{(m.damage,-(max_hp(m,c)-m.damage))}else{(energy_len(m),max_hp(m,c)-m.damage)};
  if value>score{score=value;best=Some(k);}
 }best
}
fn swap_active(p:&mut Player,k:usize,turn:i32)->Option<()>{
 if k>=p.bench.len(){return None;}let mut old=p.active.take()?;old.sleep=0;let mut incoming=p.bench.remove(k);
 incoming.active_at=turn;p.active=Some(incoming);p.bench.push(old);Some(())
}
// Attack-driven switches use in-place bench replacement; trainer/retreat
// switches remove the selected slot and append the outgoing Active.
fn swap_active_slot(p:&mut Player,k:usize,turn:i32)->Option<()>{
 let incoming=p.bench.get_mut(k)?;let mut old=p.active.take()?;old.sleep=0;std::mem::swap(incoming,&mut old);
 old.active_at=turn;p.active=Some(old);Some(())
}
fn best_bench(p:&Player,c:&[Card],mode:i32)->Option<usize>{
 let mut best=None;let mut score=(i32::MIN,i32::MIN);
 for (k,m) in p.bench.iter().enumerate(){
  if mode==2&&!has_type(&c[m.card],3){continue;}
  let hp=max_hp(m,c)-m.damage;
  let v=match mode{1=>(-hp,-c[m.card].points),2=>(energy_len(m),0),_=>(energy_len(m),hp)};
  if v>score{best=Some(k);score=v;}
 }best
}
fn mobility_target(kind:i32,p:&Player,foe:&Player,c:&[Card])->Option<usize>{
 match kind{
  56 if p.active.iter().chain(p.bench.iter()).any(|m|c[m.card].mobility_names&1!=0)=>best_bench(foe,c,1),
  59 if p.active.iter().chain(p.bench.iter()).any(|m|c[m.card].mobility_names&2!=0)=>best_bench(foe,c,0),
  57 if c[p.active.as_ref()?.card].stage==1=>best_bench(p,c,0),
  58 if p.active.as_ref()?.damage>0=>best_bench(p,c,0),
  _=>None,
 }
}
// Pilot selection uses primary types exactly as the Python pilot does.
// Engine-side type predicates use has_type instead.
fn can_heal(rule:&Card,p:&Player,c:&[Card])->bool{
 if rule.heal==0{return false;}
 if rule.heal_group==1{return p.active.iter().chain(p.bench.iter()).any(|m|m.damage>0&&count_energy(m,rule.heal_type)>0);}
 p.active.as_ref().map_or(false,|m|(m.damage>0||matches!(rule.kind,22|24)&&m.sleep>0)&&(rule.heal_type<0||c[m.card].element==rule.heal_type)&&(rule.heal_stage<0||c[m.card].stage==rule.heal_stage))
}
fn rising_target(p:&Player,c:&[Card])->Option<usize>{
 let mut mask=0;for m in p.active.iter().chain(p.bench.iter()){mask|=1u32<<c[m.card].element;}
 if mask.count_ones()<3{return None;}
 let mut best=None;let mut score=(-1,-1);
 for (k,m) in p.bench.iter().enumerate(){let v=(energy_len(m),max_hp(m,c)-m.damage);if v>score{score=v;best=Some(k);}}best
}
fn expire_tools(p:&mut Player,c:&[Card],hook:i32){
 for m in p.active.iter_mut().chain(p.bench.iter_mut()){if tool_hook(m,c,12)==hook{if let Some(id)=m.tool.take(){p.tools.push(id);}}}
}
fn board_mon(p:&Player,k:usize)->Option<&Mon>{if k==0{p.active.as_ref()}else{p.bench.get(k-1)}}
fn board_mon_mut(p:&mut Player,k:usize)->Option<&mut Mon>{if k==0{p.active.as_mut()}else{p.bench.get_mut(k-1)}}
// Fixed-width, snapshot-based board updates. Selection and validation finish
// before mutation; slots refer to the original board and may not repeat.
fn apply_board_deltas(p:&mut Player,updates:&[(usize,i32)])->Option<()>{
 let mut values=[None;4];
 for &(slot,delta) in updates{
  if slot>=values.len()||values[slot].is_some(){return None;}
  values[slot]=Some(board_mon(p,slot)?.damage.checked_add(delta)?.max(0));
 }
 for (slot,value) in values.into_iter().enumerate(){
  if let Some(damage)=value{board_mon_mut(p,slot)?.damage=damage;}
 }
 Some(())
}
fn adjust_selected(p:&mut Player,delta:i32,select:impl Fn(&Mon)->bool)->Option<()>{
 let mut updates=[(0,0);4];let mut n=0;
 for slot in 0..1+p.bench.len(){
  if let Some(m)=board_mon(p,slot){if select(m){if n>=updates.len(){return None;}updates[n]=(slot,delta);n+=1;}}
 }
 apply_board_deltas(p,&updates[..n])
}
fn grant_target(rule:&Card,p:&Player,c:&[Card])->Option<usize>{
 if !(62..=69).contains(&rule.kind){return None;}
 let mask=1i32<<(rule.kind-62);
 (0..1+p.bench.len()).find(|&slot|board_mon(p,slot).map_or(false,|m|c[m.card].grant_mask&mask!=0))
}
fn hand_count(p:&Player,c:&[Card],mask:i32)->i32{
 p.hand.iter().filter(|&&id|c[id].hand_mask&mask!=0).count() as i32
}
fn apply_group_delta(p:&mut Player,values:&[i32])->Option<()>{
 if values.is_empty(){return Some(());}
 let mut plan=[(0,0);3];let n=p.bench.len();if n>plan.len(){return None;}
 for (k,m) in p.bench.iter().enumerate(){plan[k]=(k+1,*values.get(m.card)?);}
 apply_board_deltas(p,&plan[..n])
}
fn take_board_entry(owner:&mut Player,slot:usize)->Option<Mon>{
 if slot==0{owner.active.take()}else if slot<=owner.bench.len(){Some(owner.bench.remove(slot-1))}else{None}
}
// Direct attachment damage is not attack damage: no attack-triggered Tool hooks.
fn remove_board_entry(owner:&mut Player,slot:usize,c:&[Card],direct:bool,from_attack:bool)->Option<i32>{
 let mut knocked=take_board_entry(owner,slot)?;let hook=tool_hook(&knocked,c,13);
 discard_units(&mut owner.discard_energy,knocked.energy.drain(..));knocked.stack.push(knocked.card);
 if direct&&hook==2{let n=knocked.stack.len().min(10-owner.hand.len());owner.hand.extend(knocked.stack.drain(..n));}
 owner.discard.extend(knocked.stack);
 if from_attack&&hook==1{let n=5usize.saturating_sub(owner.hand.len());draw(owner,n);}
 if let Some(id)=knocked.tool{owner.tools.push(id);}
 Some(c[knocked.card].points)
}
fn remove_active_ko(owner:&mut Player,c:&[Card],direct:bool,from_attack:bool)->Option<i32>{
 remove_board_entry(owner,0,c,direct,from_attack)
}
// Entries identify original owner/slot; caller supplies the existing lifecycle
// context. Validate the entire plan first, then preserve caller order and
// compensate only for earlier removals from the same indexed collection.
#[derive(Clone,Copy)] struct Removal {owner:usize,slot:usize,direct:bool,from_attack:bool}
// Collect against the original snapshot before scoring or moving any entry.
fn collect_lethal_removals(players:&[Player;2],c:&[Card],defender:usize,direct_mask:u8)->Option<([Removal;8],usize)>{
 let mut plan=[Removal{owner:0,slot:0,direct:false,from_attack:false};8];let mut n=0;
 if defender>=2{return None;}
 for (owner,p) in players.iter().enumerate(){
  if p.bench.len()>3{return None;}
  for slot in 0..1+p.bench.len(){
   if let Some(m)=board_mon(p,slot){if m.damage>=max_hp(m,c){
    plan[n]=Removal{owner,slot,direct:owner==defender&&direct_mask&(1<<slot)!=0,from_attack:owner==defender};n+=1;
   }}
  }
 }
 Some((plan,n))
}
fn settle_removals(players:&mut [Player;2],c:&[Card],plan:&[Removal])->Option<()>{
 let mut seen=[0u8;2];
 for removal in plan{
  let owner=removal.owner;let slot=removal.slot;
  if owner>=2||slot>=4||seen[owner]&(1u8<<slot)!=0{return None;}
  if board_mon(&players[owner],slot).is_none(){return None;}
  seen[owner]|=1u8<<slot;
 }
 let mut removed=[0u8;2];
 for removal in plan{
  let owner=removal.owner;let slot=removal.slot;
  let prior=if slot==0{0}else{(removed[owner]&((1u8<<slot)-1)&!1u8).count_ones() as usize};
  let points=remove_board_entry(&mut players[owner],slot-prior,c,removal.direct,removal.from_attack)?;
  removed[owner]|=1u8<<slot;players[1-owner].points+=points;
 }
 Some(())
}
fn transfer_target(rule:&Card,p:&Player,c:&[Card])->Option<usize>{
 if !(70..=77).contains(&rule.kind)||rule.transfer_kind<0{return None;}
 let mask=1i32<<(rule.kind-70);
 if c[p.active.as_ref()?.card].transfer_mask&mask==0{return None;}
 let mut best=None;let mut n=0;
 for (k,m) in p.bench.iter().enumerate(){let amount=count_energy(m,rule.transfer_kind);if has_type(&c[m.card],rule.transfer_kind)&&amount>n{best=Some(k);n=amount;}}
 best
}
// Match the experimental Python pilot's fail-closed owner selection.
fn strip_target(p:&Player,foe:&Player)->Option<usize>{
 (0..1+foe.bench.len()).find(|&slot|board_mon(foe,slot).map_or(false,|m|
  m.tool.is_some()&&!p.active.iter().chain(p.bench.iter()).any(|own|own==m)))
}
fn remove_external_modifier(p:&mut Player,foe:&mut Player,slot:usize,c:&[Card],turn:i32,i:usize,finished:&mut bool,winner:&mut i32)->Option<()>{
 let m=board_mon_mut(foe,slot)?;let tool_id=m.tool.take()?;let lethal=m.damage>=max_hp(m,c);foe.tools.push(tool_id);
 if lethal{
  p.points+=remove_board_entry(foe,slot,c,false,false)?;
  if p.points>=3||foe.active.is_none()&&foe.bench.is_empty(){*finished=true;*winner=i as i32;}
  else if foe.active.is_none(){let k=best_bench(foe,c,0)?;let mut next=foe.bench.remove(k);next.active_at=turn;foe.active=Some(next);}
 }
 Some(())
}
fn gift_targets(p:&Player,c:&[Card],slots:i32)->Vec<usize>{
 let mut order:Vec<_>=(0..p.bench.len()).collect();
 order.sort_by_key(|&k|(energy_len(&p.bench[k]),-max_hp(&p.bench[k],c)));
 order.truncate(slots as usize);order
}
fn resolve_winner_and_promote(p:&mut Player,foe:&mut Player,c:&[Card],turn:i32,i:usize,finished:&mut bool,winner:&mut i32)->Option<()>{
 let own=(p.points>=3) as i32+(foe.active.is_none()&&foe.bench.is_empty()) as i32;
 let other=(foe.points>=3) as i32+(p.active.is_none()&&p.bench.is_empty()) as i32;
 if own>0||other>0{*finished=true;*winner=if own>other{i as i32}else if other>own{(1-i) as i32}else{-1};}
 else{for owner in [p,foe]{if owner.active.is_none(){let k=best_bench(owner,c,0)?;let mut next=owner.bench.remove(k);next.active_at=turn;owner.active=Some(next);}}}
 Some(())
}
fn replace_field(p:&mut Player,foe:&mut Player,c:&[Card],field:(i32,i32),turn:i32,i:usize,finished:&mut bool,winner:&mut i32)->Option<()>{
 for owner in [&mut *p,&mut *foe]{for m in owner.active.iter_mut().chain(owner.bench.iter_mut()){m.field_stage=field.0;m.field_bonus=field.1;}}
 // All modifiers are updated before collecting any lethal entries.
 let mut scores=[0,0];
 for (k,owner) in [&mut *p,&mut *foe].into_iter().enumerate(){
  let slots:Vec<_>=(0..1+owner.bench.len()).filter(|&slot|board_mon(owner,slot).map_or(false,|m|m.damage>=max_hp(m,c))).collect();
  let mut removed=0;
  for slot in slots{let adjusted=if slot==0{0}else{slot-removed};scores[1-k]+=remove_board_entry(owner,adjusted,c,false,false)?;if slot>0{removed+=1;}}
 }
 p.points+=scores[0];foe.points+=scores[1];
 resolve_winner_and_promote(p,foe,c,turn,i,finished,winner)
}
fn zone_grant(p:&mut Player,foe:&mut Player,k:usize,kind:i32,n:i32,turn:i32,i:usize,c:&[Card],finished:&mut bool,winner:&mut i32)->Option<()>{
 for _ in 0..n{
  let m=board_mon_mut(p,k)?;m.energy.push(kind);
  let damage=match (c[m.card].passive,kind){(21,1)=>30,(22,6)=>20,_=>0};
  if damage==0||*finished{continue;}
  if let Some(a)=foe.active.as_mut(){a.damage+=damage;if a.damage<max_hp(a,c){continue;}}else{continue;}
  p.points+=remove_active_ko(foe,c,false,false)?;
  if p.points>=3||foe.bench.is_empty(){*finished=true;*winner=i as i32;}
  else{let idx=best_bench(foe,c,0)?;let mut m=foe.bench.remove(idx);m.active_at=turn;foe.active=Some(m);}
 }
 Some(())
}
fn activate_family(p:&mut Player,opponent:&mut Player,c:&[Card],turn:i32,i:usize,finished:&mut bool,winner:&mut i32)->Option<()>{
 let n=1+p.bench.len();
 for k in 0..n{
  if *finished{break;}
  let m=board_mon(p,k)?;if m.ability_turn==turn{continue;}
  let rule=&c[m.card];let [zone,target,amount,recoil,heal,draw_n]=rule.ability_rule;
  if rule.passive==17{
   let mut total=0;for j in 0..n{if j!=k{let donor=board_mon_mut(p,j)?;total+=take_type(donor,6);}}
   if total>0{let m=board_mon_mut(p,k)?;grant(m,6,total);m.ability_turn=turn;}
  }else if rule.passive==18&&c[p.active.as_ref()?.card].element==2{
   let mut total=0;for donor in &mut p.bench{if c[donor.card].element==2{total+=take_type(donor,2);}}
   grant(p.active.as_mut()?,2,total);
  }else if rule.generated_id>=0{
   if p.hand.len()<10{p.hand.push(rule.generated_id as usize);board_mon_mut(p,k)?.ability_turn=turn;}
  }else if amount>0||heal>0||draw_n>0{
   if zone>=0&&p.zone!=zone{continue;}
   if target==2&&c[p.active.as_ref()?.card].element!=zone{continue;}
   if recoil>0&&m.damage+recoil>=max_hp(m,c){continue;}
   if heal>0&&p.active.as_ref()?.damage==0{continue;}
   if draw_n>0&&(p.deck.is_empty()||p.hand.len()>=10){continue;}
   board_mon_mut(p,k)?.ability_turn=turn;
   if amount>0{zone_grant(p,opponent,if target==2{0}else{k},zone,amount,turn,i,c,finished,winner)?;}
   if recoil>0{board_mon_mut(p,k)?.damage+=recoil;}
   if heal>0{let a=p.active.as_mut()?;a.damage=(a.damage-heal).max(0);}
   if draw_n>0{draw(p,draw_n as usize);}
  }
 }
 Some(())
}
// Ordered, bounded resource sources; preserve the exact number and order
// of random tape reads, including no draw for singleton/initial sources.
fn advance_resource(p:&mut Player,initial:bool,tape:&[i32],pos:&mut usize)->Option<()>{
 if initial{p.zone_now=-1;p.available=0;return Some(());}
 let next=if p.zone_count==1{p.zones[0]}else{p.zones[below(p.zone_count,tape,pos)?]};
 p.zone_now=p.zone_next;p.zone_next=next;p.available=1;Some(())
}
fn has_zone(p:&Player,zone:i32)->bool{p.zones[..p.zone_count].contains(&zone)}
fn step(s:&mut State,c:&[Card],tape:&[i32])->Option<()> {
 let i=s.current;let j=1-i;let first_turn=s.turn==0 && i==s.first;
 let other_hand=s.p[j].hand.len();let (left,right)=s.p.split_at_mut(1);let (p,opponent)=if i==0{(&mut left[0],&mut right[0])}else{(&mut right[0],&mut left[0])};p.turns+=1;p.supporter=0;p.discount=0;p.stadium_used=0;p.draw_mask=0;p.used=0;p.retreated=0;advance_resource(p,first_turn,tape,&mut s.consumed)?;
 if !first_turn && p.hand.len()<10 {if let Some(card)=p.deck.pop(){p.hand.push(card)}}
 let mut hit=false;let mut direct_ko=false;let mut direct_mask=0u8;
 'actions: {
 if let Some(k)=p.hand.iter().position(|&id|is_stadium(c[id].kind)&&s.stadium.map_or(true,|old|c[old].name!=c[id].name)){
  let old=field_profile(s.stadium.map(|id|&c[id]));s.stadium=Some(p.hand.remove(k));p.stadium_used|=1;
  let new=field_profile(s.stadium.map(|id|&c[id]));
  if old!=new{replace_field(p,opponent,c,new,s.turn,i,&mut s.finished,&mut s.winner)?;if s.finished{break 'actions;}}
 }
 let stadium=s.stadium.map(|id|&c[id]);let field=field_profile(stadium);
 if let Some(rule)=stadium{if rule.stadium_flips>0&&!p.deck.is_empty()&&(p.hand.len() as i32)<rule.stadium_cap{
  let mut heads=0;for _ in 0..rule.stadium_flips{heads+=(below(2,tape,&mut s.consumed)?==0) as i32;s.coins+=1;}
  p.draw_mask|=1<<rule.kind;if heads==rule.stadium_flips{let n=if rule.stadium_draw==0{rule.stadium_cap-p.hand.len() as i32}else{rule.stadium_draw};draw(p,n as usize);}
 }}
 if let Some(k)=p.hand.iter().position(|&id|{let d=&c[id];d.kind==1||d.kind==5||(d.kind==4&&!p.deck.is_empty())||((d.kind==9||d.kind==10)&&switch_target(d,opponent,c).is_some())||(d.kind==13&&!p.bench.is_empty()&&p.active.as_ref().map_or(false,|m|m.sleep==0&&best_attack(m,p.zone,c).is_none()&&c[m.card].retreat>0))}){
  let id=p.hand.remove(k);let rule=&c[id];let kind=rule.kind;p.supporter=1;
  if kind==1{draw(p,2);}
  else if kind==5{p.deck.append(&mut p.hand);shuffle(&mut p.deck,tape,&mut s.consumed)?;draw(p,other_hand);}
  else if kind==13{p.discount+=rule.retreat_discount;}
  else if kind==9||kind==10{let k=switch_target(rule,opponent,c)?;swap_active(opponent,k,s.turn)?;}
  else {let mut viewed=Vec::new();for _ in 0..3{if let Some(id)=p.deck.pop(){viewed.push(id);}}
   let priority=|id:usize|{let d=&c[id];(trainer_priority(d.kind),d.stage,d.hp)};
   let mut chosen=0;for k in 1..viewed.len(){if priority(viewed[k])>priority(viewed[chosen]){chosen=k;}}
   p.hand.push(viewed.remove(chosen));p.deck.extend(viewed);shuffle(&mut p.deck,tape,&mut s.consumed)?;
  }
 }else if let Some(k)=p.hand.iter().position(|&id|{let d=&c[id];matches!(d.kind,24..=27)&&can_heal(d,p,c)||d.kind==28&&p.deck.iter().any(|&x|c[x].mart==1)||d.kind==29&&rising_target(p,c).is_some()||matches!(d.kind,56..=59)&&mobility_target(d.kind,p,opponent,c).is_some()||matches!(d.kind,48..=50)&&p.deck.iter().any(|&x|c[x].search_mask&search_mask_for_trainer(d.kind)!=0)||grant_target(d,p,c).is_some()||d.kind==83&&opponent.hand.len() as i32>(d.op_param-opponent.points).max(0)||d.kind==85&&p.deck.iter().any(|&id|c[id].filtered_mask&d.filter_bit!=0)}){
  let id=p.hand.remove(k);let d=&c[id];p.supporter=1;
  if d.kind==28{
   let mut pool:Vec<usize>=p.deck.iter().enumerate().filter(|(_,x)|c[**x].mart==1).map(|(i,_)|i).collect();
   let n=pool.len();let count=2.min(n).min(10-p.hand.len());let mut slots=Vec::with_capacity(count);
   for i in 0..count{let j=below(n-i,tape,&mut s.consumed)?;slots.push(pool[j]);pool[j]=pool[n-i-1];}
   p.hand.extend(slots.iter().map(|&j|p.deck[j]));slots.sort_unstable();for &j in slots.iter().rev(){p.deck.remove(j);}
  }else if d.kind==29{let k=rising_target(p,c)?;swap_active(p,k,s.turn)?;}
  else if matches!(d.kind,48..=50){if let Some(k)=random_slot(&p.deck,c,|x|x.search_mask&search_mask_for_trainer(d.kind)!=0,tape,&mut s.consumed)?{p.hand.push(p.deck.remove(k));}}
  else if matches!(d.kind,56..=59){let k=mobility_target(d.kind,p,opponent,c)?;if matches!(d.kind,56|59){swap_active(opponent,k,s.turn)?;}else{swap_active(p,k,s.turn)?;}}
  else if (62..=69).contains(&d.kind){let slot=grant_target(d,p,c)?;zone_grant(p,opponent,slot,d.grant_kind,d.grant_n,s.turn,i,c,&mut s.finished,&mut s.winner)?;if s.finished{return None;}}
  else if d.kind==83{opponent.deck.append(&mut opponent.hand);shuffle(&mut opponent.deck,tape,&mut s.consumed)?;draw(opponent,(d.op_param-opponent.points).max(0) as usize);}
  else if d.kind==85{filtered_search(d,p,c,tape,&mut s.consumed)?;}
  else if d.heal_group==1{adjust_selected(p,-d.heal,|m|count_energy(m,d.heal_type)>0)?;}
  else{let m=p.active.as_mut()?;m.damage=(m.damage-d.heal).max(0);if d.kind==24{m.sleep=0;}}
 }
 if let Some(k)=p.hand.iter().position(|&id|matches!(c[id].kind,11|12)&&switch_target(&c[id],opponent,c).is_some()){
  let id=p.hand.remove(k);p.items.push(id);let target=switch_target(&c[id],opponent,c)?;swap_active(opponent,target,s.turn)?;
 }
 loop{let basics:Vec<usize>=p.deck.iter().copied().filter(|&id|c[id].kind==0&&c[id].stage==0).collect();
  if basics.is_empty(){break;}
  if let Some(k)=p.hand.iter().position(|&id|c[id].kind==3){
   let found=basics[below(basics.len(),tape,&mut s.consumed)?];
   let loc=p.deck.iter().position(|&id|id==found)?;p.deck.remove(loc);p.items.push(p.hand.remove(k));p.hand.push(found);
  }else{break;}
 }
 if opponent.hand.len()>3{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==7){p.items.push(p.hand.remove(k));opponent.deck.append(&mut opponent.hand);shuffle(&mut opponent.deck,tape,&mut s.consumed)?;draw(opponent,3);}}
 // Process original hand order exactly once (as Python tuple(p.hand) does).
 let search_items:Vec<_>=p.hand.iter().copied().filter(|&id|matches!(c[id].kind,51..=55)).collect();
 for id in search_items{let kind=c[id].kind;
  let legal=match kind{51=>!opponent.hand.is_empty(),52..=54=>!p.deck.is_empty(),55=>p.discard.iter().any(|&x|c[x].kind==0&&c[x].stage==0&&has_type(&c[x],2)),_=>false};
  if !legal{continue;}let k=p.hand.iter().position(|&x|x==id)?;p.items.push(p.hand.remove(k));
  if kind==54{let x=p.deck.pop()?;if c[x].kind==0&&has_type(&c[x],4){p.hand.push(x);}else{p.deck.insert(0,x);}}
  if kind==55{let k=random_slot(&p.discard,c,|x|x.kind==0&&x.stage==0&&has_type(x,2),tape,&mut s.consumed)??;p.hand.push(p.discard.remove(k));}
 }
 let flutes=p.hand.iter().filter(|&&id|c[id].kind==60).count();
 for _ in 0..flutes{if opponent.bench.len()>=3{break;}
  let Some((k,_))=opponent.discard.iter().enumerate().filter(|(_,id)|c[**id].kind==0&&c[**id].stage==0).min_by_key(|(k,id)|(c[**id].hp,*k)) else{break;};
  let item=p.hand.iter().position(|&id|c[id].kind==60)?;p.items.push(p.hand.remove(item));
  opponent.bench.push(Mon{card:opponent.discard.remove(k),damage:0,energy:Vec::new(),entered:s.turn,active_at:-1,evolved:-1,ability_turn:-1,sleep:0,tool:None,stack:Vec::new(),field_stage:field.0,field_bonus:field.1});
 }
 while p.active.as_ref()?.damage>0{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==2){p.items.push(p.hand.remove(k));let m=p.active.as_mut()?;m.damage=(m.damage-20).max(0);}else{break;}}
 while p.active.as_ref()?.damage>0&&!p.active.as_ref()?.energy.is_empty(){if let Some(k)=p.hand.iter().position(|&id|c[id].kind==8){p.items.push(p.hand.remove(k));let m=p.active.as_mut()?;m.damage=(m.damage-40).max(0);let idx=below(m.energy.len(),tape,&mut s.consumed)?;p.discard_energy[m.energy.remove(idx) as usize]+=1;}else{break;}}
 for kind in 20..=22{
  let count=p.hand.iter().filter(|&&id|c[id].kind==kind).count();
  for _ in 0..count{
   let k=match p.hand.iter().position(|&id|c[id].kind==kind&&can_heal(&c[id],p,c)){Some(k)=>k,None=>break};
   let id=p.hand.remove(k);let d=&c[id];let mut amount=d.heal;let mut returned=false;
   if d.heal_mode==1{amount=0;loop{let head=below(2,tape,&mut s.consumed)?==0;s.coins+=1;if !head{break;}amount+=d.heal;}}
   if d.heal_mode==2{returned=below(2,tape,&mut s.consumed)?==0;s.coins+=1;}
   let m=p.active.as_mut()?;m.damage=(m.damage-amount).max(0);if kind==22&&m.sleep>0{below(1,tape,&mut s.consumed)?;m.sleep=0;}if returned{p.hand.push(id);}else{p.items.push(id);}
  }
 }
 if p.active.as_ref()?.sleep>0{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==23){p.items.push(p.hand.remove(k));p.active.as_mut()?.sleep=0;}}
 while p.bench.len()<3{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==0 && c[id].stage==0){let card=p.hand.remove(k);p.bench.push(Mon{card,damage:0,energy:Vec::new(),entered:s.turn,active_at:-1,evolved:-1,ability_turn:-1,sleep:0,tool:None,stack:Vec::new(),field_stage:field.0,field_bonus:field.1});}else{break;}}
 if p.turns>1{
  for k in 0..1+p.bench.len(){
   let m=board_mon(p,k)?;
   if c[m.card].stage!=0||m.entered==s.turn||m.evolved==s.turn{continue;}
   let Some(item)=p.hand.iter().position(|&id|c[id].kind==84) else{break;};
   let evo=p.hand.iter().copied().find(|&id|c[id].kind==0&&c[id].stage==2&&c[id].skip_parent==c[m.card].name&&c[id].hp>m.damage);
   if let Some(id)=evo{
    p.items.push(p.hand.remove(item));let j=p.hand.iter().position(|&x|x==id)?;p.hand.remove(j);
    advance_level(board_mon_mut(p,k)?,id,s.turn);
   }
  }
 }
 if p.turns>1{for k in 0..1+p.bench.len(){
  let m=board_mon(p,k)?;if m.entered==s.turn||m.evolved==s.turn{continue;}
  let old=&c[m.card];if let Some(j)=p.hand.iter().position(|&id|c[id].kind==0&&c[id].stage==old.stage+1&&c[id].parent==old.name&&c[id].hp>m.damage){
   let id=p.hand.remove(j);let m=board_mon_mut(p,k)?;advance_level(m,id,s.turn);
   if c[id].passive==15&&has_zone(p,1)&&has_type(&c[p.active.as_ref()?.card],1){
    zone_grant(p,opponent,0,1,1,s.turn,i,c,&mut s.finished,&mut s.winner)?;
    if s.finished{break 'actions;}
   }
  }
 }}
 for m in p.active.iter_mut().chain(p.bench.iter_mut()){
  if m.tool.is_none(){if let Some(k)=p.hand.iter().position(|&id|is_tool(c[id].kind)){m.tool=Some(p.hand.remove(k));if status_protection(m,c){m.sleep=0;}}}
 }
 activate_family(p,opponent,c,s.turn,i,&mut s.finished,&mut s.winner)?;
 if s.finished{break 'actions;}
 let board_items:Vec<_>=p.hand.iter().copied().filter(|&id|matches!(c[id].kind,70..=78|81|82)).collect();
 for id in board_items{
  let rule=&c[id];
  if rule.kind==78{
   if let Some(slot)=strip_target(p,opponent){
    let k=p.hand.iter().position(|&x|x==id)?;p.items.push(p.hand.remove(k));
    remove_external_modifier(p,opponent,slot,c,s.turn,i,&mut s.finished,&mut s.winner)?;
    if s.finished{break 'actions;}
   }
  }else if matches!(rule.kind,81|82){
   if let Some(slot)=scoped_item_target(rule,p,c){
    let loc=p.hand.iter().position(|&x|x==id)?;p.items.push(p.hand.remove(loc));
    if rule.kind==81{recover_resource(p,rule.op_param)?;}
    else{let heads=below(2,tape,&mut s.consumed)?==0;s.coins+=1;if heads{zone_grant(p,opponent,slot,rule.op_param,1,s.turn,i,c,&mut s.finished,&mut s.winner)?;if s.finished{break 'actions;}}}
   }
  }else if let Some(k)=transfer_target(rule,p,c){
   let loc=p.hand.iter().position(|&x|x==id)?;p.items.push(p.hand.remove(loc));
   let count=take_type(&mut p.bench[k],rule.transfer_kind);grant(p.active.as_mut()?,rule.transfer_kind,count);
  }
 }
 if stadium.map_or(false,|r|r.kind==86)&&p.zone_now>=0&&p.used==0&&p.stadium_used&2==0&&p.zone_count>1{
  let m=p.active.as_ref()?;
  if has_type(&c[m.card],p.zone_next)&&!has_type(&c[m.card],p.zone_now){
   p.discard_energy[p.zone_now as usize]+=1;p.stadium_used|=2;advance_resource(p,false,tape,&mut s.consumed)?;
  }
 }
 if !first_turn {p.used=1;p.available=0;let zone=p.zone_now;p.zone_now=-1;zone_grant(p,opponent,0,zone,1,s.turn,i,c,&mut s.finished,&mut s.winner)?;}
 if s.finished{break 'actions;}
 let active=p.active.as_ref()?;
 if active.sleep==0&&best_attack(active,p.zone,c).is_none()&&!p.bench.is_empty(){while retreat_cost(active,c,p.discount,stadium)>0{if let Some(k)=p.hand.iter().position(|&id|c[id].kind==6&&c[id].retreat_discount>0){let id=p.hand.remove(k);p.items.push(id);p.discount+=c[id].retreat_discount;}else{break;}}}
 if active.sleep==0&&best_attack(active,p.zone,c).is_none() && energy_len(active)>=retreat_cost(active,c,p.discount,stadium){
  let mut target=None;let mut score=-1;
  for (k,m) in p.bench.iter().enumerate(){if let Some(a)=best_attack(m,p.zone,c){
   let at=&c[m.card].attacks[a];let v=at.damage+15*(at.coin==1) as i32;if v>score{target=Some(k);score=v;}
  }}
  if let Some(k)=target{
   let old=p.active.as_mut()?;let cost=retreat_cost(old,c,p.discount,stadium);discard_units(&mut p.discard_energy,old.energy.drain(..cost as usize));
   swap_active(p,k,s.turn)?;p.retreated=1;
  }
 }
 let a=p.active.as_ref()?;
 if let Some(k)=best_attack(a,p.zone,c){
  let attack=&c[a.card].attacks[k];
  if attack.entry_required==1&&a.active_at!=s.turn{
   // The reference ends this action without direct damage.
  }else if attack.gift_slots>0{
   if attack.gift_required==1&&!has_zone(p,attack.gift_kind){return None;}
   for k in gift_targets(p,c,attack.gift_slots){zone_grant(p,opponent,k+1,attack.gift_kind,1,s.turn,i,c,&mut s.finished,&mut s.winner)?;if s.finished{break;}}
  }else if attack.random_rolls>0{
   let n=1+opponent.bench.len();let mut counts=[0i32;4];
   for _ in 0..attack.random_rolls{counts[below(n,tape,&mut s.consumed)?]+=1;}
   let metal_scrum=opponent.active.iter().chain(opponent.bench.iter()).any(|m|c[m.card].passive==20);
   let mut reaction=0;
   for slot in 0..n{if counts[slot]==0{continue;}let foe=board_mon_mut(opponent,slot)?;
    let damage=opposing_damage(a,foe,c,counts[slot]*attack.random_unit,stadium,slot==0,metal_scrum);
    foe.damage+=damage;if damage>0&&foe.damage>=max_hp(foe,c){direct_mask|=1<<slot;}
    if slot==0{reaction=reaction_damage(foe,c,damage);}
   }
   p.active.as_mut()?.damage+=reaction;hit=true;
  }else if attack.allocation_slots>0{
   let plan=ranked_allocations(p,c,attack.allocation_type,attack.allocation_slots);
   let mut heads=0;for _ in 0..attack.allocation_slots{heads+=(below(2,tape,&mut s.consumed)?==0) as usize;s.coins+=1;}
   for k in plan.into_iter().take(heads){grant(&mut p.bench[k],attack.allocation_type,1);}
  }else if attack.movement==1{if let Some(k)=best_bench(p,c,0){swap_active(p,k,s.turn)?;}}else if attack.search>0{
   if attack.search==6{let heads=below(2,tape,&mut s.consumed)?==0;s.coins+=1;
    if heads&&!opponent.hand.is_empty(){let k=below(opponent.hand.len(),tape,&mut s.consumed)?;opponent.deck.push(opponent.hand.remove(k));shuffle(&mut opponent.deck,tape,&mut s.consumed)?;}
   }else if (attack.search==4&&p.bench.len()<3)||(attack.search!=4&&p.hand.len()<10){
    let mask=1<<(attack.search-1);if let Some(k)=random_slot(&p.deck,c,|x|x.search_mask&mask!=0,tape,&mut s.consumed)?{
     let id=p.deck.remove(k);if attack.search==4{p.bench.push(Mon{card:id,damage:0,energy:Vec::new(),entered:s.turn,active_at:-1,evolved:-1,ability_turn:-1,sleep:0,tool:None,stack:Vec::new(),field_stage:field.0,field_bonus:field.1});}else{p.hand.push(id);}
    }
   }
  }else{
  let mut damage=attack.damage;
  if attack.flips>0||attack.per_passive>0||attack.typed_energy>=0{
   let supporters=p.active.iter().chain(p.bench.iter()).filter(|m|c[m.card].passive==1).count() as i32;
   let flips=attack.flips+attack.per_passive*supporters+count_energy(a,attack.typed_energy);
   let mut heads=0;for _ in 0..flips{heads+=(below(2,tape,&mut s.consumed)?==0) as i32;s.coins+=1;}
   let amount=if attack.per_head<0{attack.damage}else{attack.per_head};
   damage=if attack.add==1{damage+amount*heads}else{amount*heads};
  }
  if attack.until_tails>0{let mut tails=false;for _ in 0..1024{let head=below(2,tape,&mut s.consumed)?==0;s.coins+=1;if !head{tails=true;break;}damage+=attack.until_tails;}if !tails{return None;}}
  if attack.coin==2{damage+=30*p.bench.len() as i32;}
  if attack.coin==11&&stadium.is_some(){damage+=40;}
  if attack.hand_mask>0{damage=hand_count(p,c,attack.hand_mask)*attack.hand_multiplier;}
  let damage_before_metric=damage;
  if attack.metric>0{
   let foe=opponent.active.as_ref()?;
   let metric=match attack.metric{1=>energy_len(foe),2=>energy_len(foe)+energy_len(a),3=>(c[foe.card].passive!=0) as i32,
    4=>(c[foe.card].stage==0) as i32,5=>(c[foe.card].stage>0) as i32,6=>c[foe.card].is_ex,7=>p.points,
    8=>(p.bench.len()+opponent.bench.len()) as i32,9=>a.damage,10=>foe.damage,11=>p.supporter,
    12=>count_energy(a,5),13=>count_energy(a,1),14=>count_energy(a,3),
    15=>p.active.iter().chain(p.bench.iter()).map(|m|count_energy(m,3)).sum(),
    16=>p.active.iter().chain(p.bench.iter()).map(|m|count_energy(m,4)).sum(),17=>a.tool.is_some() as i32,18=>p.active.iter().chain(p.bench.iter()).filter(|m|m.tool.is_some()).count() as i32,_=>return None};
   let bonus=attack.multiplier*if attack.threshold<0{metric}else{(metric>=attack.threshold) as i32};
   damage=if attack.replace==1{bonus}else{damage+bonus};
  }
  // Match the existing Python reference's modifier order: metrics 13, 15, 16
  // are resolved after the training eligibility check, unlike the other metrics.
  let training_base=if matches!(attack.metric,13|15|16){damage_before_metric}else{damage};
  if training_base>0&&c[a.card].stage==1{damage+=stadium.map_or(0,|r|r.training);}
  if damage>0&&c[a.card].pikachu==1&&a.tool.map_or(false,|id|c[id].kind==47){damage+=30;}
  let metal_scrum=opponent.active.iter().chain(opponent.bench.iter()).any(|m|c[m.card].passive==20);
  let foe=opponent.active.as_mut()?;
  damage=opposing_damage(a,foe,c,damage,stadium,true,metal_scrum);
  foe.damage+=damage;direct_ko=damage>0&&foe.damage>=max_hp(foe,c);
  if attack.sleep_rule>0&&!condition_shield(foe,c){foe.sleep=attack.sleep_rule;}
  let reaction=reaction_damage(foe,c,damage);
  p.active.as_mut()?.damage+=reaction;
  if attack.attach>0{if attack.attach_required==1||has_zone(p,attack.attach_type){grant(p.active.as_mut()?,attack.attach_type,attack.attach);}else if attack.attach_required==2{return None;}}
  for _ in 0..attack.deck_discard{if let Some(id)=p.deck.pop(){let kind=c[id].kind;if kind==0{p.discard.push(id);}else if is_tool(kind){p.tools.push(id);}else if is_item(kind){p.items.push(id);}}}
  if attack.coin==3{let m=p.active.as_mut()?;m.damage=(m.damage-30).max(0);}
  if attack.coin==4&&p.hand.len()<10{if let Some(card)=p.deck.pop(){p.hand.push(card);}}
  if attack.heal>0{let m=p.active.as_mut()?;m.damage=(m.damage-attack.heal).max(0);}
  draw(p,attack.draw_self as usize);draw(opponent,attack.draw_foe as usize);
  if attack.discard_mode>0{let m=p.active.as_mut()?;match attack.discard_mode{
    1=>{remove_type(m,attack.discard_type,attack.discard_n)?;p.discard_energy[attack.discard_type as usize]+=attack.discard_n;},
    2=>{let count=attack.discard_n.min(energy_len(m));for _ in 0..count{let idx=below(m.energy.len(),tape,&mut s.consumed)?;p.discard_energy[m.energy.remove(idx) as usize]+=1;}},
    3=>discard_units(&mut p.discard_energy,m.energy.drain(..)),
    _=>return None,
   }
  }
  if attack.recoil>0&&(attack.recoil_on_ko==0||direct_ko){p.active.as_mut()?.damage+=attack.recoil;}
  if attack.movement==2&&!direct_ko&&!veil(opponent.active.as_ref()?,c){if let Some(k)=best_bench(opponent,c,0){swap_active_slot(opponent,k,s.turn)?;}}
  if attack.movement==3&&p.active.as_ref().map_or(false,|m|m.damage<max_hp(m,c)){
   if let Some(k)=best_bench(p,c,2){swap_active_slot(p,k,s.turn)?;}
  }
  if attack.remove_hand==1{remove_first_supporter(opponent,c);}
  apply_group_delta(p,&attack.group_delta)?;
  if attack.random_bench>0&&!opponent.bench.is_empty(){
   let k=below(opponent.bench.len(),tape,&mut s.consumed)?;
   let a=p.active.as_ref()?;let foe=&mut opponent.bench[k];
   let damage=opposing_damage(a,foe,c,attack.random_bench,stadium,false,metal_scrum);
   foe.damage+=damage;if damage>0&&foe.damage>=max_hp(foe,c){direct_mask|=1<<(k+1);}
  }
  hit=true;
  }
 }
 } // actions
 if hit{
  if direct_ko{direct_mask|=1;}
  if s.p[i].active.as_ref().map_or(false,|m|tool_hook(m,c,13)==3){for _ in 0..direct_mask.count_ones(){draw(&mut s.p[i],1);}}
  let (pending,n)=collect_lethal_removals(&s.p,c,j,direct_mask)?;
  settle_removals(&mut s.p,c,&pending[..n])?;
  let (left,right)=s.p.split_at_mut(1);
  resolve_winner_and_promote(&mut left[0],&mut right[0],c,s.turn,0,&mut s.finished,&mut s.winner)?;
 }
 let stadium=s.stadium.map(|id|&c[id]);
 // Giant Bomb expires even if the last attack finished the game.
 expire_tools(&mut s.p[j],c,4);
 if !s.finished{
  let p=&mut s.p[i];
  if p.turns==1{for m in p.active.iter_mut().chain(p.bench.iter_mut()){if c[m.card].passive==16{m.energy.push(3);}}}
  if let Some(m)=p.active.as_mut(){if tool_hook(m,c,12)==1{m.damage=(m.damage-10).max(0);}}
  if p.active.as_ref().map_or(false,|m|c[m.card].passive==5){draw(p,1);}
  if let Some(rule)=stadium{if rule.end_floor>p.hand.len() as i32{let n=(rule.end_floor-p.hand.len() as i32) as usize;draw(p,n);}
   if rule.end_heal>0{adjust_selected(p,-rule.end_heal,|m|count_energy(m,2)>0)?;}
  }
  expire_tools(&mut s.p[j],c,2);
  for owner in [i,j]{let p=&mut s.p[owner];for m in p.active.iter_mut().chain(p.bench.iter_mut()){
   if tool_hook(m,c,12)==3&&2*(max_hp(m,c)-m.damage)<=max_hp(m,c)&&m.damage>0{
    m.damage=(m.damage-30).max(0);p.tools.push(m.tool.take()?);
   }
  }}
 }
 // Recovery is a rule RNG event, not an attack coin. Preserve both draws even after a failure.
 if !s.finished{for owner in &mut s.p{if let Some(m)=owner.active.as_mut(){if m.sleep>0{
  let mut wakes=true;for _ in 0..m.sleep{if below(2,tape,&mut s.consumed)?!=0{wakes=false;}}if wakes{m.sleep=0;}
 }}}}
 s.turn+=1;
 if !s.finished && s.turn>=MAX_TURNS{s.finished=true;s.winner=-1;}
 else if !s.finished{s.current=j;}
 Some(())
}
fn run(input:&[i32])->Option<Vec<i32>>{
 let mut r=Read{s:input,i:0};let version=r.get()?;if !matches!(version,820|830){return None;}
 let count=r.range(1,80)?;let mut cards=Vec::new();
 for _ in 0..count{
  let kind=r.range(0,86)?;let stage=r.range(0,2)?;let name=r.range(0,79)?;let parent=r.range(-1,79)?;let hp=r.range(if kind==0{1}else{0},500)?;let points=r.range(if kind==0{1}else{0},3)?;let retreat=r.range(0,10)?;let element=r.range(0,9)?;let second_type=r.range(-1,9)?;if second_type==element||(kind!=0&&second_type>=0){return None;}let weakness=r.range(-1,9)?;let n=r.range(if kind==0{1}else{0},4)?;let switch_stage=r.range(-2,2)?;let damaged=r.range(0,1)?;let retreat_discount=r.range(0,2)?;let passive=r.range(0,30)?;let stadium_flips=r.range(0,3)?;let stadium_cap=r.range(0,10)?;let stadium_draw=r.range(0,10)?;let end_floor=r.range(0,3)?;let end_heal=r.range(0,20)?;let plaza=r.range(0,2)?;let training=r.range(0,10)?;let is_ex=r.range(0,1)?;let mart=r.range(0,1)?;let heal=r.range(0,60)?;let heal_mode=r.range(0,2)?;let heal_type=r.range(-1,7)?;let heal_stage=r.range(-1,2)?;let heal_group=r.range(0,1)?;let mut tool=[0;14];for v in &mut tool{*v=r.range(-1,120)?;}let pikachu=r.range(0,1)?;let search_mask=r.range(0,255)?;let mobility_names=r.range(0,3)?;let mut ability_rule=[0;6];for v in &mut ability_rule{*v=r.range(-1,30)?;}if ability_rule[2]>0&&!(0..=7).contains(&ability_rule[0]){return None;}let grant_mask=r.range(0,255)?;let grant_kind=r.range(-1,7)?;let grant_n=r.range(0,8)?;if (62..=69).contains(&kind){if grant_kind<0||matches!(grant_kind,1|6)||grant_n==0||grant_mask!=0{return None;}}else if grant_kind!=-1||grant_n!=0||kind!=0&&grant_mask!=0{return None;}let virtual_entry=r.range(0,1)?;let generated_id=r.range(-1,count-1)?;let hand_mask=r.range(0,255)?;if virtual_entry==1&&!matches!(kind,2|3|6|7|8|11|12|20..=23|51..=55|60)||generated_id>=0&&kind!=0||(passive>=23)!=(generated_id>=0){return None;}let transfer_mask=r.range(0,255)?;let transfer_kind=r.range(-1,7)?;if ((70..=77).contains(&kind))!=(transfer_kind>=0)||kind!=0&&transfer_mask!=0{return None;}let field_stage=r.range(-1,2)?;let field_bonus=r.range(0,50)?;if (field_stage<0)!=(field_bonus==0)||field_bonus>0&&!is_stadium(kind){return None;}let op_param=r.range(-1,7)?;if (matches!(kind,81|82|83))!=(op_param>=0)||kind==83&&op_param==0{return None;}let skip_parent=r.range(-1,79)?;if skip_parent>=0&&(kind!=0||stage!=2){return None;}
  let filtered_mask=r.range(0,255)?;let filter_bit=r.range(0,255)?;let filter_n=r.range(0,4)?;let filter_mode=r.range(0,4)?;
  if kind==85{if filter_bit.count_ones()!=1||filter_n==0{return None;}}else if filter_bit!=0||filter_n!=0||filter_mode!=0{return None;}
  let mut attacks=Vec::with_capacity(n as usize);
  for _ in 0..n{let cost=r.range(0,10)?;let mut required=[0;8];for v in &mut required{*v=r.range(0,10)?;}if required.iter().sum::<i32>()>cost{return None;}let damage=r.range(0,500)?;let coin=r.range(0,80)?;let flips=r.range(0,3)?;let per_passive=r.range(0,3)?;let typed_energy=r.range(-1,7)?;let per_head=r.range(-1,90)?;let add=r.range(0,1)?;let metric=r.range(0,18)?;let threshold=r.range(-1,30)?;let multiplier=r.range(0,90)?;let replace=r.range(0,1)?;let discard_mode=r.range(0,3)?;let discard_n=r.range(0,2)?;let discard_type=r.range(-1,7)?;let heal=r.range(0,30)?;let draw_self=r.range(0,1)?;let draw_foe=r.range(0,1)?;let recoil=r.range(0,50)?;let recoil_on_ko=r.range(0,1)?;let attach=r.range(0,2)?;let attach_type=r.range(-1,7)?;let attach_required=r.range(0,2)?;if attach>0&&(attach_type<0||attach_type==1||attach_type==6) || discard_mode==1&&discard_type<0{return None;}let deck_discard=r.range(0,2)?;let until_tails=r.range(0,50)?;let search=r.range(0,6)?;let movement=r.range(0,3)?;let allocation_slots=r.range(0,3)?;let allocation_type=r.range(-1,7)?;let sleep_rule=r.range(0,2)?;if sleep_rule>0&&(allocation_slots>0||movement>0||search>0){return None;}if (allocation_slots==0)!=(allocation_type<0)||allocation_slots>0&&(allocation_type!=4||movement!=0||search!=0){return None;}let group_len=r.range(0,count)?;if group_len!=0&&group_len!=count{return None;}let mut group_delta=Vec::with_capacity(group_len as usize);for _ in 0..group_len{group_delta.push(r.range(0,500)?);}let hand_mask=r.range(0,255)?;let hand_multiplier=r.range(0,90)?;if (hand_mask==0)!=(hand_multiplier==0){return None;}let entry_required=r.range(0,1)?;let gift_slots=r.range(0,3)?;let gift_kind=r.range(-1,7)?;let gift_required=r.range(0,1)?;if (gift_slots==0)!=(gift_kind<0)||gift_slots>0&&(matches!(gift_kind,1|6)||entry_required!=0||allocation_slots!=0||movement!=0||search!=0)||gift_slots==0&&gift_required!=0{return None;}let random_rolls=r.range(0,8)?;let random_unit=r.range(0,250)?;let random_bench=r.range(0,250)?;if (random_rolls==0)!=(random_unit==0)||random_rolls>0&&random_bench>0{return None;}let remove_hand=r.range(0,1)?;attacks.push(Attack{cost,required,damage,coin,flips,per_passive,typed_energy,per_head,add,metric,threshold,multiplier,replace,discard_mode,discard_n,discard_type,heal,draw_self,draw_foe,recoil,recoil_on_ko,attach,attach_type,attach_required,deck_discard,until_tails,search,movement,allocation_slots,allocation_type,sleep_rule,group_delta,hand_mask,hand_multiplier,entry_required,gift_slots,gift_kind,gift_required,random_rolls,random_unit,random_bench,remove_hand});}
  cards.push(Card{hp,points,retreat,element,second_type,weakness,kind,stage,name,parent,switch_stage,damaged,retreat_discount,passive,stadium_flips,stadium_cap,stadium_draw,end_floor,end_heal,plaza,training,is_ex,mart,heal,heal_mode,heal_type,heal_stage,heal_group,tool,pikachu,search_mask,mobility_names,ability_rule,grant_mask,grant_kind,grant_n,virtual_entry,generated_id,hand_mask,transfer_mask,transfer_kind,field_stage,field_bonus,op_param,skip_parent,filtered_mask,filter_bit,filter_n,filter_mode,attacks});
 }
 if cards.iter().any(|c|c.generated_id>=0&&cards[c.generated_id as usize].virtual_entry!=1){return None;}
 let turn=r.range(0,MAX_TURNS-1)?;let current=r.range(0,1)? as usize;let first=r.range(0,1)? as usize;let stadium_id=r.range(-1,count-1)?;let stadium=if stadium_id<0{None}else{let id=stadium_id as usize;if !is_stadium(cards[id].kind){return None;}Some(id)};
 let resource_width=if version==820{LEGACY_RESOURCE_WIDTH}else{r.range(LEGACY_RESOURCE_WIDTH as i32,MAX_RESOURCE_WIDTH as i32)? as usize};
 let field=field_profile(stadium.map(|id|&cards[id]));let p0=r.player(&cards,turn,field,resource_width)?;let p1=r.player(&cards,turn,field,resource_width)?;
 let tape_n=r.range(MAX_WORDS,MAX_WORDS)? as usize;let tape=input.get(r.i..r.i+tape_n)?;r.i+=tape_n;
 if r.i!=input.len() || current!=(first+(turn as usize)%2)%2{return None;}
 let mut s=State{resource_width,turn,current,first,winner:-1,finished:false,consumed:0,coins:0,stadium,p:[p0,p1]};
 let mut out=Vec::with_capacity(4096);frame(&s,&mut out);
 while !s.finished{step(&mut s,&cards,tape)?;frame(&s,&mut out);}
 Some(out)
}
#[no_mangle] pub unsafe extern "C" fn rollout_830(input:*const i32,len:usize,output:*mut i32,cap:usize)->isize{
 if input.is_null()||output.is_null()||len>16384||cap>131072{return -1;}
 match run(slice::from_raw_parts(input,len)){Some(v) if v.len()<=cap=>{std::ptr::copy_nonoverlapping(v.as_ptr(),output,v.len());v.len() as isize},_=>-1}
}
// Keep the old ABI entry point for previously serialized checkpoints.
#[no_mangle] pub unsafe extern "C" fn rollout_820(input:*const i32,len:usize,output:*mut i32,cap:usize)->isize{
 if input.is_null()||len==0||len>16384||*input!=820{return -1;}
 rollout_830(input,len,output,cap)
}
#[cfg(test)] mod tests{
 use super::*;
 #[test] fn rejection_and_shuffle(){let tape=[-1i32,0,1073741824,0];let mut pos=0;assert_eq!(below(2,&tape,&mut pos),Some(0));assert_eq!(pos,2);let mut a=[0,1,2];assert_eq!(shuffle(&mut a,&tape,&mut pos),Some(()));assert_eq!(a,[2,0,1]);assert_eq!(pos,4);assert_eq!(below(1,&tape,&mut pos),None);}
 #[test] fn mixed_units_keep_order(){
  let mut m=Mon{card:0,damage:0,energy:vec![1,2,1,0,6,2],entered:-1,active_at:-1,evolved:-1,ability_turn:-1,sleep:0,tool:None,stack:Vec::new(),field_stage:-1,field_bonus:0};
  assert_eq!(count_energy(&m,1),2);assert_eq!(remove_type(&mut m,1,1),Some(()));assert_eq!(m.energy,vec![2,1,0,6,2]);
  assert_eq!(take_type(&mut m,2),2);assert_eq!(m.energy,vec![1,0,6]);grant(&mut m,3,2);
  let mut discarded=[0;MAX_RESOURCE_WIDTH];discard_units(&mut discarded,m.energy.drain(..2));assert_eq!(m.energy,vec![6,3,3]);assert_eq!(discarded,[1,1,0,0,0,0,0,0,0]);
 }
 #[test] fn expanded_resource_accounting(){
  let mut m=synthetic_entry(0,0);
  m.energy=vec![8,1,8,0];let mut discard=[0;MAX_RESOURCE_WIDTH];
  assert_eq!(count_energy(&m,8),2);
  discard_units(&mut discard,m.energy.drain(..2));
  assert_eq!((discard[8],discard[1]),(1,1));
  discard_units(&mut discard,m.energy.drain(..));
  assert_eq!(discard.iter().sum::<i32>(),4);assert_eq!(discard[8],2);
 }
 fn synthetic_entry(card:usize,damage:i32)->Mon{
  Mon{card,damage,energy:vec![0,1],entered:-1,active_at:-1,evolved:-1,ability_turn:-1,sleep:0,tool:None,stack:Vec::new(),field_stage:-1,field_bonus:0}
 }
 fn synthetic_player()->Player{
  Player{zone:0,zones:[0,-1,-1],zone_count:1,zone_now:-1,zone_next:0,points:0,turns:0,used:0,retreated:0,available:0,discard_energy:[0;MAX_RESOURCE_WIDTH],supporter:0,discount:0,stadium_used:0,draw_mask:0,items:Vec::new(),tools:Vec::new(),deck:Vec::new(),hand:Vec::new(),discard:Vec::new(),
   active:Some(synthetic_entry(0,30)),bench:vec![synthetic_entry(1,10),synthetic_entry(2,20),synthetic_entry(3,40)]}
 }
 #[test] fn scoped_numeric_primitives(){
  let mut cards=vec![synthetic_card();5];cards[1].kind=80;cards[2].kind=81;cards[2].op_param=0;cards[3].kind=83;cards[4].kind=82;cards[4].op_param=0;
  assert!(is_tool(80)&&is_item(81)&&is_item(82)&&is_supporter(83));
  let mut p=synthetic_player();p.active.as_mut().unwrap().tool=Some(1);
  assert_eq!(opposing_damage(p.active.as_ref().unwrap(),p.active.as_ref().unwrap(),&cards,25,None,false,false),0);
  assert_eq!(opposing_damage(p.active.as_ref().unwrap(),p.active.as_ref().unwrap(),&cards,25,None,true,false),25);
  assert_eq!(scoped_item_target(&cards[2],&p,&cards),None);p.discard_energy[0]=1;
  assert_eq!(scoped_item_target(&cards[2],&p,&cards),Some(0));
  assert_eq!(recover_resource(&mut p,0),Some(()));assert_eq!(p.discard_energy[0],0);assert_eq!(p.active.as_ref().unwrap().energy,vec![0,1,0]);
  assert_eq!(recover_resource(&mut p,0),None);
  p.bench[0].card=0;assert_eq!(scoped_item_target(&cards[4],&p,&cards),Some(1));
  p.hand=vec![2,3,1,3,4];remove_first_supporter(&mut p,&cards);assert_eq!(p.hand,vec![2,1,3,4]);
 }
 fn synthetic_card()->Card{
  Card{hp:100,points:1,retreat:0,element:0,second_type:-1,weakness:-1,kind:0,stage:0,name:0,parent:-1,switch_stage:-2,damaged:0,retreat_discount:0,passive:0,stadium_flips:0,stadium_cap:0,stadium_draw:0,end_floor:0,end_heal:0,plaza:0,training:0,is_ex:0,mart:0,heal:0,heal_mode:0,heal_type:-1,heal_stage:-1,heal_group:0,tool:[0;14],pikachu:0,search_mask:0,mobility_names:0,ability_rule:[0;6],grant_mask:0,grant_kind:-1,grant_n:0,virtual_entry:0,generated_id:-1,hand_mask:0,transfer_mask:0,transfer_kind:-1,field_stage:-1,field_bonus:0,op_param:-1,skip_parent:-1,filtered_mask:0,filter_bit:0,filter_n:0,filter_mode:0,attacks:Vec::new()}
 }
 fn damages(p:&Player)->Vec<i32>{p.active.iter().chain(p.bench.iter()).map(|m|m.damage).collect()}
 #[test] fn board_deltas_validate_entire_plan_before_commit(){
  let mut p=synthetic_player();let original=damages(&p);
  assert_eq!(apply_board_deltas(&mut p,&[(1,20),(4,1)]),None);assert_eq!(damages(&p),original);
  assert_eq!(apply_board_deltas(&mut p,&[(1,20),(1,-20)]),None);assert_eq!(damages(&p),original);
  assert_eq!(apply_board_deltas(&mut p,&[(1,20),(2,i32::MAX)]),None);assert_eq!(damages(&p),original);
  assert_eq!(apply_board_deltas(&mut p,&[(3,-50),(1,5)]),Some(()));assert_eq!(damages(&p),[30,15,20,0]);
  assert_eq!(adjust_selected(&mut p,-10,|m|m.damage>=20),Some(()));assert_eq!(damages(&p),[20,15,10,0]);
 }
 #[test] fn compiled_descriptors_preserve_order_and_atomicity(){
  let mut p=synthetic_player();let mut cards=vec![synthetic_card();5];
  cards[4].kind=62;cards[1].grant_mask=1;cards[2].grant_mask=1;
  assert_eq!(grant_target(&cards[4],&p,&cards),Some(1));
  cards[0].grant_mask=1;assert_eq!(grant_target(&cards[4],&p,&cards),Some(0));
  cards[4].kind=63;assert_eq!(grant_target(&cards[4],&p,&cards),None);
  let original=damages(&p);assert_eq!(apply_group_delta(&mut p,&[0,10]),None);assert_eq!(damages(&p),original);
  assert_eq!(apply_group_delta(&mut p,&[99,10,20,0]),Some(()));assert_eq!(damages(&p),[30,20,40,40]);
 }
 #[test] fn generated_entries_and_hand_masks_are_independent(){
  let mut p=synthetic_player();let mut cards=vec![synthetic_card();5];
  cards[4].kind=20;cards[4].virtual_entry=1;cards[4].hand_mask=2;cards[3].hand_mask=2;
  cards[0].generated_id=4;cards[0].passive=23;
  let mut foe=synthetic_player();let(mut finished,mut winner)=(false,-1);
  p.hand=vec![3,1];
  assert_eq!(activate_family(&mut p,&mut foe,&cards,1,0,&mut finished,&mut winner),Some(()));
  assert_eq!(p.hand,[3,1,4]);assert_eq!(hand_count(&p,&cards,2),2);
  assert_eq!(activate_family(&mut p,&mut foe,&cards,1,0,&mut finished,&mut winner),Some(()));assert_eq!(p.hand.len(),3);
  p.hand=vec![1;10];assert_eq!(activate_family(&mut p,&mut foe,&cards,2,0,&mut finished,&mut winner),Some(()));
  assert_eq!(p.active.as_ref().unwrap().ability_turn,1);assert_eq!(p.hand.len(),10);
 }
 #[test] fn board_operation_selection_and_modifier_removal(){
  let mut p=synthetic_player();let mut foe=synthetic_player();let mut cards=vec![synthetic_card();6];
  cards[4].kind=70;cards[4].transfer_kind=0;cards[0].transfer_mask=1;
  p.bench[0].energy=vec![0,1,0];p.bench[1].energy=vec![0,0,0];p.bench[2].energy=vec![1];
  assert_eq!(transfer_target(&cards[4],&p,&cards),Some(1));
  assert_eq!(gift_targets(&p,&cards,2),[2,0]);
  cards[5].kind=31;cards[5].tool[0]=20;cards[5].tool[1]=-1;cards[5].tool[2]=-1;
  foe.active.as_mut().unwrap().tool=Some(5);foe.active.as_mut().unwrap().damage=100;
  assert_eq!(strip_target(&p,&foe),Some(0));let(mut finished,mut winner)=(false,-1);
  assert_eq!(remove_external_modifier(&mut p,&mut foe,0,&cards,1,0,&mut finished,&mut winner),Some(()));
  assert_eq!(p.points,1);assert_eq!(foe.tools,[5]);assert_eq!(foe.discard,[0]);assert!(!finished);
  assert_eq!(foe.active.as_ref().unwrap().card,1);
 }
 #[test] fn strip_selection_rejects_equal_cross_owner_entries(){
  let mut p=synthetic_player();let mut foe=synthetic_player();
  p.active.as_mut().unwrap().tool=Some(4);foe.active.as_mut().unwrap().tool=Some(4);
  assert!(p.active==foe.active); // value equality, separate ownership
  assert_eq!(strip_target(&p,&foe),None);
  foe.bench[1].tool=Some(4);
  assert_eq!(strip_target(&p,&foe),Some(2));
  p.bench[1].tool=Some(4);
  assert_eq!(strip_target(&p,&foe),None);
  foe.active.as_mut().unwrap().energy.push(2);
  assert_eq!(strip_target(&p,&foe),Some(0));
 }
 #[test] fn field_replacement_and_direct_slot_mask(){
  let mut p=synthetic_player();let mut foe=synthetic_player();let cards=vec![synthetic_card();4];
  let(mut finished,mut winner)=(false,-1);
  assert_eq!(replace_field(&mut p,&mut foe,&cards,(0,20),1,0,&mut finished,&mut winner),Some(()));
  assert_eq!(max_hp(p.active.as_ref().unwrap(),&cards),120);
  p.active.as_mut().unwrap().damage=105;foe.bench[1].damage=105;
  assert_eq!(replace_field(&mut p,&mut foe,&cards,(-1,0),2,0,&mut finished,&mut winner),Some(()));
  assert_eq!([p.points,foe.points],[1,1]);assert_eq!(p.discard,[0]);assert_eq!(foe.discard,[2]);assert!(!finished);
  let mut players=[synthetic_player(),synthetic_player()];
  players[1].bench[0].damage=100;players[1].bench[1].damage=100;
  let (plan,n)=collect_lethal_removals(&players,&cards,1,1<<2).unwrap();
  assert_eq!(n,2);assert!(!plan[0].direct);assert!(plan[1].direct);
 }
 #[test] fn batch_removal_preserves_original_slots_and_order(){
  let mut players=[synthetic_player(),synthetic_player()];let cards=vec![synthetic_card();4];
  let remove=|owner,slot|Removal{owner,slot,direct:false,from_attack:false};
  let bad=[remove(0,1),remove(1,4)];assert_eq!(settle_removals(&mut players,&cards,&bad),None);
  assert_eq!(settle_removals(&mut players,&cards,&[remove(0,1),remove(0,1)]),None);
  assert_eq!(players[0].bench.len(),3);assert!(players[0].discard.is_empty());assert_eq!(players[1].points,0);
  let plan=[remove(0,3),remove(1,0),remove(0,1),remove(0,0)];
  assert_eq!(settle_removals(&mut players,&cards,&plan),Some(()));
  assert_eq!(players[0].discard,[3,1,0]);assert_eq!(players[1].discard,[0]);
  assert_eq!(players[0].bench.iter().map(|m|m.card).collect::<Vec<_>>(),[2]);
  assert_eq!(players[1].bench.len(),3);assert!(players.iter().all(|p|p.active.is_none()));
  assert_eq!(players[0].discard_energy,[3,3,0,0,0,0,0,0,0]);assert_eq!(players[1].discard_energy,[1,1,0,0,0,0,0,0,0]);
  assert_eq!([players[0].points,players[1].points],[1,3]);
  let mut ascending=[synthetic_player(),synthetic_player()];
  assert_eq!(settle_removals(&mut ascending,&cards,&[]),Some(()));
  assert_eq!(settle_removals(&mut ascending,&cards,&[remove(0,1),remove(0,3)]),Some(()));
  assert_eq!(ascending[0].discard,[1,3]);assert_eq!(ascending[0].bench[0].card,2);
  assert_eq!(ascending[1].points,2);
 }
 // Exhaust all lethal masks for two full four-entry boards, both defender
 // identities and direct flags. Verify stable ordering and conservation.
 #[test] fn lethal_snapshot_exhaustive(){
  let mut cards=vec![synthetic_card();5];cards[4].tool[0]=20;cards[4].tool[1]=-1;cards[4].tool[2]=-1;
  for mask in 0u16..256{for defender in 0..2{for direct in [false,true]{
   let mut players=[synthetic_player(),synthetic_player()];
   for owner in 0..2{for slot in 0..4{
    let m=board_mon_mut(&mut players[owner],slot).unwrap();
    if slot==3{m.tool=Some(4);}
    let limit=max_hp(m,&cards);
    m.damage=if mask&(1u16<<(owner*4+slot))!=0{limit}else{limit-1};
   }}
   let (plan,n)=collect_lethal_removals(&players,&cards,defender,direct as u8).unwrap();
   assert_eq!(n,mask.count_ones() as usize);
   let expected:Vec<_>=(0..8).filter(|&k|mask&(1u16<<k)!=0).map(|k|(k/4,k%4)).collect();
   assert_eq!(plan[..n].iter().map(|r|(r.owner,r.slot)).collect::<Vec<_>>(),expected);
   for r in &plan[..n]{assert_eq!(r.direct,direct&&r.owner==defender&&r.slot==0);assert_eq!(r.from_attack,r.owner==defender);}
   assert_eq!(settle_removals(&mut players,&cards,&plan[..n]),Some(()));
   for owner in 0..2{
    let removed:Vec<_>=(0..4).filter(|&slot|mask&(1u16<<(owner*4+slot))!=0).collect();
    let survivors:Vec<_>=(0..4).filter(|slot|!removed.contains(slot)).collect();
    let p=&players[owner];assert_eq!(p.discard,removed);
    assert_eq!(p.active.iter().chain(p.bench.iter()).map(|m|m.card).collect::<Vec<_>>(),survivors);
    assert_eq!(players[1-owner].points,removed.len() as i32);
    assert_eq!(p.discard_energy,[removed.len() as i32,removed.len() as i32,0,0,0,0,0,0,0]);
    assert_eq!(p.tools.len(),removed.contains(&3) as usize);
   }
  }}}
  // A sparse snapshot must not invent absent entries.
  let mut players=[synthetic_player(),synthetic_player()];
  players[0].active=None;players[0].bench.clear();players[1].bench.truncate(1);
  players[1].bench[0].damage=100;
  let (plan,n)=collect_lethal_removals(&players,&cards,1,1).unwrap();
  assert_eq!(n,1);assert_eq!((plan[0].owner,plan[0].slot,plan[0].direct),(1,1,false));
 }
 #[test] fn ordered_resource_source_rng(){
  let mut p=synthetic_player();let mut pos=0;
  assert_eq!(advance_resource(&mut p,false,&[],&mut pos),Some(()));
  assert_eq!((p.zone_now,p.zone_next,pos),(0,0,0));
  p.zones=[6,2,1];p.zone_count=3;p.zone=6;p.zone_next=2;
  let tape=[-1i32,1073741824,0];
  assert_eq!(advance_resource(&mut p,true,&tape,&mut pos),Some(()));assert_eq!((p.zone_now,p.zone_next,pos),(-1,2,0));
  assert_eq!(advance_resource(&mut p,false,&tape,&mut pos),Some(()));assert_eq!((p.zone_now,p.zone_next,pos),(2,2,2));
  assert_eq!(advance_resource(&mut p,false,&tape,&mut pos),Some(()));assert_eq!((p.zone_now,p.zone_next,pos),(2,6,3));
  assert_eq!(advance_resource(&mut p,false,&tape,&mut pos),None);assert_eq!((p.zone_now,p.zone_next,pos),(2,6,3));
  assert!(has_zone(&p,1));assert!(!has_zone(&p,0));
 }
 #[test] fn rejects_invalid(){assert!(run(&[]).is_none());assert!(run(&[800,1,0]).is_none());}
}


