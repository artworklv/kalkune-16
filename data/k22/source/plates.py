"""Plan drawings, A3 PDF, DXF and SVG. Python 3 + ReportLab + Pillow.
Optional K22_FONTS points to a directory with Arial.ttf / Arial Bold.ttf.
Linux also accepts /usr/share/fonts/truetype/dejavu/DejaVuSans*.ttf."""
from geometry import *
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A3,landscape
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit,ImageReader
from PIL import Image
import os,io
import xml.etree.ElementTree as ET
out=ROOT/'drawings'
for k,s in [('r',''),('b',' Bold')]:
 fn=Path(os.environ.get('K22_FONTS','/System/Library/Fonts/Supplemental'))/('Arial'+s+'.ttf')
 if not fn.is_file():fn=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold' if s else '')+'.ttf')
 fm.registerFont(TTFont(k,str(fn)))
X,Y=landscape(A3)
file=ROOT/'Kalkunes22_Atlas.pdf'; c=canvas.Canvas(str(file),pagesize=(X,Y))
c.setTitle('Kalkūnes 22   /   Недостроенный дом до сноса');c.setAuthor('Архитектурная реконструкция по фотографиям')
ink='#192F3B';slate='#395463';light='#D7E0DF';wash='#F0F4F2';green='#006C68';rust='#B44723';paper='#FFFFFF'
col={'Route':'#265DB1','Footprint':'#E9EDEA','Main':'#203847','Pier':'#576D78','Partition':'#88989B','Opening':'#D84818','Void':'#FFFFFF','Step':'#087C78','StepFill':'#CBDFDA','Board':'#B89459','Edge':'#A6B4B5','Brick':'#C9B89B','Panel':'#96A0A0','Hole':'#23373F','Rim':'#877965','Cap':'#495967','Plinth':'#9C907D','Joint':'#405764','Cut':'#CFDBD8','Arrow':'#00736C'}
def text(x,y,s,fs=12,co=ink,b=False,align='l'):
 f='b' if b else 'r';w=fm.stringWidth(s,f,fs)
 l=x-{'c':.5,'r':1,'l':0}[align]*w
 assert l>=0 and l+w<X and 0<=y<Y,(x,y,s,w)
 c.setFillColor(HexColor(co));c.setFont(f,fs);c.drawString(l,Y-y,s)
 return w
def para(x,y,s,w,fs=13,step=18,co=slate):
 for a in simpleSplit(s,'r',fs,w):text(x,y,a,fs,co);y+=step
 return y
def line(x,y,r,t,co=light,lw=1):
 c.setLineWidth(lw);c.setStrokeColor(HexColor(co));c.line(x,Y-y,r,Y-t)
def rectp(x,y,w,h,co):
 c.setFillColor(HexColor(co));c.rect(x,Y-y-h,w,h,stroke=0,fill=1)
def head(i,title,label):
 text(40,32,'KALKŪNES 22     /     KALKŪNI                                            55.846958° N    26.484153° E',10,green,1)
 text(X-40,32,'МОДЕЛЬ ДО СНОСА      /      '+('%02d'%i),10,green,1,'r')
 line(40,44,X-40,44,ink,1)
 text(40,82,title,27,ink,1)
 text(X-40,80,label,12,slate,0,'r')
def foot(s='Размеры в метрах относятся к модели. Планировка помещений и положение каналов условны.'):
 line(40,794,X-40,794)
 text(40,814,s,10,slate)
 text(X-40,814,'K22   /   РЕКОНСТРУКЦИЯ ПО ФОТО',10,green,1,'r')
 c.showPage()
photos={}
def photo(s,x,y,w,h,fill=True):
 if s not in photos:
  im=Image.open(ROOT/'views'/(s+'.png'))
  if im.mode=='RGBA':
   new=Image.new('RGB',im.size,(243,245,243));new.paste(im,mask=im.getchannel('A'));im=new
  stream=io.BytesIO();im.convert('RGB').save(stream,'JPEG',quality=90);stream.seek(0)
  photos[s]=(ImageReader(stream),*im.size)
 im,r,t=photos[s];m=(max if fill else min)(w/r,h/t)
 c.saveState();q=c.beginPath();q.rect(x,Y-y-h,w,h);c.clipPath(q,stroke=0)
 c.drawImage(im,x+(w-r*m)/2,Y-y-h+(h-t*m)/2,width=r*m,height=t*m);c.restoreState()
def label(x,y,s,co=green):
 text(x,y,s,11,co,1)
def row(x,y,a,b,w):
 text(x,y,a,12,slate);text(x+w,y,b,12,ink,1,'r');line(x,y+9,x+w,y+9)
def url(x,y,s,u):
 w=text(x,y,s,11.2,green,1);line(x,y+2,x+w,y+2,green,.5);c.linkURL(u,(x,Y-y-5,x+w,Y-y+11),relative=0,thickness=0)
def poly(kind,pts,fill=True,width=.034):parts.append((kind,pts,fill,width))
def box2(key,x,y,r,t):poly(key,[(x,y),(r,y),(r,t),(x,t)])
def seg(key,*pts,w=.03):poly(key,pts,False,w)
def step(s):
 w,l,tag,a,b,e,f,q,r,u,v,n=s
 def pt(i,j):return (a+(e-a)*i+(q-a)*j,b+(f-b)*i+(r-b)*j)
 poly('StepFill',[pt(0,0),pt(1,0),pt(1,1),pt(0,1)])
 for j in range(n+1):seg('Step',pt(0,j/n),pt(1,j/n),w=.028)
 for i in [0,1]:seg('Step',pt(i,0),pt(i,1))
 seg('Arrow',pt(.5,.12),pt(.5,.91),w=.065)
 seg('Arrow',pt(.34,.75),pt(.5,.91),pt(.66,.75),w=.062)
def plan(f):
 global parts
 parts=[]
 height=(zlev(f)+1.2 if f<6 else TOP+.155 if f==6 else ROOF+.12)
 for w in ['A','B','J']:
  box2('Footprint',*rect(w,0,0,L if w!='J' else W,D if w!='J' else J))
  if f in (1,2,3,4,5):
   for j in [8,24] if w!='J' else []:box2('Footprint',*rect(w,j-1.6,-1.24,j+1.6,0))
  for l,r,a,b in coreholes(w,f):
   box2('Void',*rect(w,l,a,r,b))
   if f==6:
    x,y,v,t=rect(w,l,a,r,b);seg('Step',(x,y),(v,t));seg('Step',(x,t),(v,y))
 for w,lv,cat,k,x,y,z,r,t,h,tag in elements:
  if cat=='Slab' or cat=='Roof':continue
  if z<=height<h or (f==7 and w=='J' and cat=='Cap') or (f==7 and lv=='ROOF' and cat in ['OpenDucts','RoofSeam']):
   key={'Boarding':'Board','Partitions':'Partition','Ribbon':'Pier','Recess':'Pier','OpenDucts':'Main','RoofSeam':'Edge','Passage':'Main'}.get(cat,'Main')
   box2(key,x,y,r,t)
  if f in (1,2,3,4,5) and cat in ['DeckEdge','SillStub'] and level(f)==lv:
   box2('Edge',x,y,r,t)
 for item in stairs:
  if item[1]==level(f) or (f==5 and item[1]=='F4') or (f==1 and item[1]=='B1'):step(item)
 for o in holes:
  x,y,r,t=[o[k] for k in ('x0','y0','x1','y1')]
  box2('Opening',x,y,r,t)
  seg('Void',(x+.03,y+.03),(r-.03,t-.03),w=.049);seg('Void',(r-.03,y+.03),(x+.03,t-.03),w=.049)
 if f<=5:
  seg('Route',*PATH_J,w=.145)
  seg('Route',(4.90,2.95),(5.4,2.65),(4.90,2.35),w=.145)
  seg('Route',(-8.24,-.73),(-7.94,-1.23),(-7.64,-.73),w=.145)
 return parts
def sheet(name,p,bounds):
 # CAD layers separate concrete, walls and through holes. Local X east on the page, Y up.
 x,y,r,t=bounds
 b=['0','SECTION','2','HEADER','9','$ACADVER','1','AC1015','9','$INSUNITS','70','6','0','ENDSEC','0','SECTION','2','ENTITIES']
 svg=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {-t} {r-x} {t-y}" width="{(r-x)*22}" height="{(t-y)*22}">','<title>Kalkunes 22 / '+name+' / reconstruction</title>']
 for key,q,fill,sz in p:
  pts=' '.join(f'{a:.4f},{-b:.4f}' for a,b in q)
  svg.append(f'<polygon points="{pts}" fill="{col[key]}"/>' if fill else f'<polyline points="{pts}" stroke="{col[key]}" stroke-width="{sz:.4f}" fill="none"/>')
  if key=='Footprint':continue
  for (a,e),(c1,d) in zip(q,list(q[1:])+([q[0]] if fill else [])):
   if abs(a-c1)+abs(e-d)<.00001:continue
   b.extend(['0','LINE','100','AcDbEntity','8',key.upper(),'62',str({'Opening':1,'Step':4,'Arrow':4,'Board':2,'Partition':8,'Route':5}.get(key,7)),'100','AcDbLine','10',f'{a:.5f}','20',f'{e:.5f}','30','0','11',f'{c1:.5f}','21',f'{d:.5f}','31','0'])
 (out/(name+'.dxf')).write_text('\n'.join(b+['0','ENDSEC','0','EOF','']),encoding='ascii')
 (out/(name+'.svg')).write_text('\n'.join(svg+['</svg>']));ET.parse(out/(name+'.svg'))
def draw(p,x0,y0,k,axes=False):
 for key,q,fill,sz in p:
  path=c.beginPath();px,py=q[0];path.moveTo(x0+k*px,Y-y0+k*py)
  for a,b in q[1:]:path.lineTo(x0+k*a,Y-y0+k*b)
  if fill:path.close()
  c.setFillColor(HexColor(col[key]));c.setStrokeColor(HexColor(col[key]));c.setLineWidth(max(.24,sz*k))
  c.drawPath(path,stroke=int(not fill),fill=int(fill))
def elevation(w,rear):
 global parts
 parts=[]
 box2('Hole',0,0,32,ROOF)
 def flat(row):
  x,y,z,r,t,h=row[4:10]
  if w=='A':a,b,p,q=y+L,t+L,-r,-x
  else:a,b,p,q=L+G-r,L+G-x,D-t,D-y
  if rear:a,b=32-b,32-a
  return a,b,p,q
 rows=[o for o in elements if o[0]==w and o[2] not in ('Flight','MidLanding','OpenDucts','Partitions','Structure','Attic','RoofSeam','EndWall')]
 for o in sorted(rows,key=lambda a:flat(a)[3] if rear else -flat(a)[2]):
  a,b,s,e=flat(o)
  if (rear and s<9.5) or (not rear and e>1.8):continue
  t=max(0,o[6]);h=o[9]
  if t>=h:continue
  key={'Silicate':'Brick','RainBrick':'Rim','WashedStone':'Panel','Closure':'Board','Cast':'Plinth','Bitumen':'Cap','Weathered':'Cap','Foundation':'Plinth'}[o[3]]
  box2(key,a,t,b,h)
  if o[2] in ('DeckEdge','SillStub','Lintel','Cap','Pilaster','DeckCheeks'):seg('Joint',(a,t),(b,t),w=.015)
 for x in [0,31.67]:box2('Brick',x,.26,x+.33,ROOF)
 box2('Plinth',0,0,32,.26);box2('Cap',-.07,ROOF,32.07,ROOF+.17)
 seg('Main',(-.4,0),(32.4,0))
 return parts
def section(u):
 global parts
 parts=[]
 # Wing A. Cut at a constant local u. Horizontal axis on drawing is v.
 for w,f,cat,mat,x,y,a,r,t,h,tag in elements:
  if w!='A' or not y<=u-L<t:continue
  color='Main' if cat in ('Slab','Roof','MidLanding','Entry') else 'Partition' if cat=='Partitions' else 'Pier' if cat=='Ribbon' else 'Brick'
  box2(color,-r,a,-x,h)
 for item in stairs:
  if item[0]!='A':continue
  vs,fs=stair_mesh(item);n=len(vs)//2
  if min(vs[0][1],vs[n][1])<=u-L<=max(vs[0][1],vs[n][1]):
   poly('Step',[(-p[0],p[2]) for p in vs[:n]])
 for o in holes:
  if o['wing']=='A' and o['y0']<=u-L<=o['y1']:
   for x in (-o['x0'],-o['x1']):seg('Opening',(x,-2.32),(x,16.15),w=.04)
   x=-(o['x0']+o['x1'])/2
   for i in range(-1,15):seg('Opening',(x,i+.15),(x,i+.75),w=.035)
 seg('Main',(-2.2,0),(-1.25,0));seg('Main',(12.8,0),(14,0))
 return parts

def scale(x,y,k):
 for i in range(5):rectp(x+i*2*k,y,2*k,4,ink if i%2==0 else light)
 for i in (0,2,4,6,8,10):text(x+i*k,y+17,str(i) if i<10 else '10 м',9,slate,0,'c')
def legend(x,y,entries):
 for i,(kind,desc) in enumerate(entries):
  z=y+i*23
  rectp(x,z-9,15,10,col[kind])
  if kind=='Opening':
   line(x+1,z-8,x+14,z, paper,.9);line(x+1,z,x+14,z-8,paper,.9)
  text(x+24,z,desc,11.3,slate)
def dim(a,b,y,s):
 line(a,y,b,y,slate,.6)
 for x in (a,b):line(x,y-4,x,y+4,slate,.8)
 w=fm.stringWidth(s,'r',10)+10
 rectp((a+b-w)/2,y-6,w,14,paper)
 text((a+b)/2,y+3,s,10,slate,0,'c')
def pl(c0,x,y):
 rectp(x-11,y-13,22,22,green);text(x,y+3,c0,12,paper,1,'c')
def rear_elevation():
 global parts
 parts=[]
 # Looking along -Y. Plot only the exterior band over the walk-through.
 box2('Hole',0,0,6.06,TOP+.40)
 for w,lv,cat,m,x,y,a,r,t,h,tag in sorted(elements,key=lambda q:q[8]):
  if w!='J' or t<J-.01 or r<=-2.06 or x>=4 or h<=0:continue
  if cat in ('Roof','OpenDucts','Slab','Attic'):continue
  k={'WashedStone':'Panel','Silicate':'Brick','Weathered':'Cap','Cast':'Plinth'}.get(m,'Brick')
  box2(k,max(0,4-r),max(0,a),min(6.06,4-x),h)
 for f in [2,3,4,5]:seg('Joint',(0,zlev(f)-T),(6.06,zlev(f)-T),w=.015)
 seg('Main',(-.25,0),(6.31,0))
 return parts
def zoom_link(f):
 # The same data are used for larger ink-scale views. Clip rectangles at
 # the edges of the two wings. Only the J channels occur within this area.
 clip=(-13,-1.73,6.12,7.36);x0,y0,x1,y1=clip
 detail=[]
 for kind,q,fill,sz in plan(f):
  if fill:
   xx,yy=zip(*q)
   a,b=max(min(xx),x0),max(min(yy),y0)
   d,e=min(max(xx),x1),min(max(yy),y1)
   if d-a>1e-5 and e-b>1e-5:detail.append((kind,[(a,b),(d,b),(d,e),(a,e)],True,sz))
  elif all(x0<=x<=x1 and y0<=y<=y1 for x,y in q):detail.append((kind,q,False,sz))
 return detail,clip
def main():
 head(1,'Недостроенный дом в Калкунах','Kalkūnes iela 22    /    Augšdaugavas novads, Latvija')
 photo('Court',40,106,X-80,512,False)
 line(40,650,X-40,650,ink,1)
 for x,x1,title,body in [
 (40,390,'01   /   Облик со двора','Слева выступают кирпичные лестничные клетки. Справа видны открытые лоджии. Под соединительным блоком оставлен проход.'),
 (421,765,'02   /   Состояние здания','На верхних этажах нет рам, стёкол и дверных полотен. Светлые заделки внизу можно скрыть отдельным слоем. Внутренние каналы открыты.'),
 (802,X-39,'03   /   Точность','Фасады воссозданы по фотографиям. Размеры, внутренние стены, лестницы и позиции каналов приняты для 3D-модели. Обмерных планов нет.')]:
  label(x,678,title);para(x,711,body,x1-x,13,18)
 foot('Все иллюстрации в атласе получены из модели. Альбом предназначен для визуализации и редактирования геометрии.')
 head(2,'Два крыла и угловой блок','Ориентация модели    /    без привязки осей к северу')
 photo('Aerial',40,109,663,466,False)
 photo('Outside',40,589,332,178,False)
 label(395,626,'ОБРАТНЫЙ РАКУРС')
 para(395,654,'Над проходом открыта широкая лоджия. Выше видны три пары проёмов. Крупный план перехода приведён на листе 14.',290)
 line(732,109,732,770)
 x=760
 for i,(a,s) in enumerate([
 ('A   /   Левое крыло во дворе','Два выступа с четырьмя парами узких проёмов в каждом. Между лестницами идут полосы бетона с каменной крошкой. Торец глухой.'),
 ('B   /   Правое крыло во дворе','Четыре вертикальных ряда лоджий. Два ряда в центре стоят рядом. За кирпичными боковыми стенками видно углубление до окон и дверей.'),
 ('J   /   Переход между крыльями','Из подвала и с каждого жилого этажа можно пройти в другое крыло на том же уровне. В J нет лестниц. На первом этаже путь между крыльями пересекает наружный проход.')]):
  y=135+i*126;label(x,y,a);para(x,y+26,s,373)
 label(x,522,'РАЗМЕРЫ В МОДЕЛИ')
 for i,(a,b) in enumerate([('Каждое крыло без выступов','32,00 × 12,40 м'),('Угловой блок','16,40 × 6,40 м'),('Высота этажа','2,80 м'),('Перекрытие типового этажа','0,22 м'),('Глубина лоджий в крыльях A и B','1,39 м'),('Проход со двора','2,50 м')]):
  row(x,557+i*34,a,b,389)
 foot('Оси на плане соответствуют Blender. Справа находится +X, сверху +Y, высота отсчитывается от земли по +Z.')
 pages=[
 ('Подвал','−2,32','Void','Переход между подвалами','Синяя линия показывает путь из подвала крыла A в подвал крыла B через J. Все четыре лестницы расположены в основных крыльях. В самом переходе нет ступеней.','Красным отмечены проекции каналов на пол. Через перекрытие над подвалом проходят все 14 каналов, в том числе два в J.','Плита первого этажа','+0,48 м'),
 ('Первый этаж','+0,48','Court','Заделки проёмов','На фотографиях первый этаж почти полностью закрыт светлыми вставками. Все вставки собраны в отдельной коллекции Boarding. Верхние этажи остаются открытыми.','В переходе пол остаётся на отметке +0,48 м. В наружном проходе покрытие понижается от места пересечения к обоим выходам.','Ширина прохода со двора','2,50 м'),
 ('Второй этаж','+3,28','Transition','Лоджия над проходом','Со стороны улицы между торцом крыла B и выступом из кирпича оставлен единый пролёт без центрального простенка. Парапет изображён на листе 14.','За парапетом устроена площадка. В задней стене есть незаполненный дверной проём. Глубина площадки принята по пропорциям фотографии.','Глубина в свету','1,42 м'),
 ('Третий этаж','+6,08','Storey','Типовой уровень','Аксонометрия показывает этот этаж со снятыми верхними уровнями. Разрывы в перегородках обозначают дверные проёмы. Лоджии остаются открытыми.','Границы отдельных квартир и их номера по внешним фотографиям установить нельзя.','Глубина основной части','12,40 м'),
 ('Четвёртый этаж','+8,88','Detail','Лоджии','За край плиты выступают кирпичные стенки. Внутри оставлены фрагменты низких бетонных ограждений. Сплошных экранов и остекления на фасаде нет.','В обоих крыльях чередуются широкие и узкие пролёты. Ритм лоджий различается.','Два модуля фасада','3,20 и 6,40 м'),
 ('Пятый этаж','+11,68','Skin','Последний жилой уровень','На этом листе показаны марши, которые приходят снизу. Выше жилых помещений проходит низкая техническая полость с горизонтальной щелью в фасаде.','Оконные проёмы оставлены без рам. Каналы продолжаются через чердачное перекрытие.','Верх плиты чердака','+14,48 м'),
 ('Технический чердак','+14,48','Channel','Открытые шахты','Секущая плоскость проходит под верхним поясом. Бирюзовые кресты показывают проёмы над лестницами в A и B. В J таких проёмов нет. Красные обозначают только инженерные каналы.','Высота под кровлей в крыльях 1,07 м. Над угловым блоком остаётся лишь узкая полость.','Щель под верхним поясом','0,44 м'),
 ('Кровля','+15,71','OpenTop','Открытые оголовки','У каждого выхода есть бортик. В центре оставлено настоящее отверстие. Оно проходит через кровельный слой и бетонную плиту. Крышек и решёток нет.','Показаны обе отметки верха бетонной плиты. Поверх них в модели лежит покрытие толщиной 45 мм.','Плита над угловым блоком','+14,88 м')]
 k=72/25.4*1000/200
 for f,(title,z,pic,sub,s,t,a,b) in enumerate(pages):
  code=level(f);head(f+3,title,code+'     /     '+z+' м       •       1:200 на A3')
  p=plan(f);sheet('%02d_'%f+code,p,(-14,-33,37,15))
  draw(p,231,311,k);line(775,108,775,769)
  pl('A',280,550);pl('B',491,346);pl('J',115,194)
  if f in (2,3,4,5):
   text(258,148,'ПЕРЕХОД   /   ЛИСТ 14',10,green,1,'r')
   text(258,165,'широкий пролёт' if f==2 else 'парные проёмы',10,slate,0,'r')
   line(240,175,240,207,green,.85)
   line(203,210,284,210,green,1.3)
   for xx in (203,284):line(xx,207,xx,214,green,1.1)
  if f==7:
   for o in holes:
    xx=231+.5*k*(o['x0']+o['x1']);yy=311-.5*k*(o['y0']+o['y1'])
    after=o['wing']=='A' and o['type']!='T'
    if o['wing']=='J':after=o['type']=='V'
    if o['wing']=='B':
     rectp(xx-16,yy-21,32,10,col['Footprint']);text(xx,yy-12,o['id'],9.2,ink,1,'c')
    else:text(xx+(11 if after else -11),yy+3,o['id'],9.2,ink,1,'l' if after else 'r')
   label(348,437,'КОДЫ НА КРОВЛЕ')
   for j,st in enumerate(['V    Кирпичная шахта','S    Бетонная шахта','T    Проём в перекрытии']):text(348,465+23*j,st,13,slate)
   para(348,555,'Коды совпадают со строками в channels.csv. Первой буквой обозначена часть здания.',295)
  dim(231+4*k,231+36*k,100,'32,00 м')
  dim(231-12.4*k,231,782,'12,40 м')
  x=810
  label(x,118,sub.upper())
  photo(pic,x,137,340,209,pic not in ['Court','Storey','Transition'])
  y=para(x,377,s,336,13,18)
  y=para(x,y+9,t,336,13,18)
  assert y<540,(code,y)
  row(x,550,a,b,340)
  label(x,596,'УСЛОВНЫЕ ОБОЗНАЧЕНИЯ')
  ent=[('Main','Стена или край плиты'),('Pier','Бетонная панель'),('Partition','Перегородка'),('Step','Марш и направление подъёма'),('Opening','Технический канал')]
  if not f:ent=[('Main','Стена подвала'),('Step','Лестница наверх'),('Opening','Проекция канала на пол')]
  if f==1:ent.append(('Board','Съёмная заделка проёма'))
  if f==6:ent=[('Main','Стенки и опоры'),('Step','Проём над лестницей'),('Opening','Сквозной канал')]
  if f==7:ent=[('Main','Бортик и край кровли'),('Opening','Сквозной канал')]
  if f<=5:ent.append(('Route','Переход A — J — B на одном уровне'))
  legend(x,624,ent);scale(505,734,k)
  text(320,743,'Основной план  1:200 на A3',10,slate)
  if f<=5:
   label(338,459,'ПЕРЕХОД J     /     ФРАГМЕНТ   1:150',col['Route'])
   v,clip=zoom_link(f)
   draw(v,590,625,k*4/3)
   text(440,681,'A',11,ink,1,'c')
   text(710,578,'B',11,ink,1)
   text(552,486,'J',11,ink,1,'c')
   text(338,705,'Схема всех уровней и вид изнутри на листе 15.',10.6,slate)
  if f in (1,2,3,4,5):
   if f==1:
    line(259,295,291,393,green,1);line(291,393,336,393,green,1);text(342,397,'проход под блоком J',12,green,1)
  foot('Локальные оси модели. A и B обозначают крылья, J обозначает угловой блок. Размеры и высоты приняты для визуализации.')
 head(11,'Четыре фасада','Развёртки отдельных крыльев    /    1:200 на A3')
 for i,(w,back) in enumerate([('A',False),('B',True),('A',True),('B',False)]):
  x=68+(i%2)*576;y=374+(i//2)*317
  v=elevation(w,back);name=w+('_Loggias' if back else '_Stairs')
  sheet(name,v,(-1,-.5,33,16.7));draw(v,x,y,k)
  label(x,y-242,w+'    /    '+('ЛОДЖИИ' if back else 'ЛЕСТНИЦЫ')+'      ·      '+('СО ДВОРА' if i<2 else 'ВНЕШНЯЯ СТОРОНА'))
  dim(x,x+32*k,y+18,'32,00 м')
 for j,(key,s) in enumerate([('Brick','Кирпич'),('Panel','Панели с крошкой'),('Hole','Пустые проёмы'),('Board','Вставки первого этажа')]):
  legend(68+[0,149,366,564][j],760,[(key,s)])
 scale(952,746,k)
 foot('Лестничные окна показаны на промежуточных площадках. Цвет проёмов условный. Стык крыльев вынесен на лист 02.')
 head(12,'Разрезы левого крыла','Перпендикулярно фасаду A    /    1:125 на A3')
 for i,(u,cap,sub,s) in enumerate([(7.24,'01    /    Лестница','Первый марш','Верхние марши поднимаются к выступу лестничной клетки. В подвал ведёт отдельный прямой марш.'),
 (5.74,'02    /    Кирпичный канал V','A-V01','Линии показывают границы свободного просвета. У шахты три боковые стенки, четвёртая сторона открыта в помещение.'),
 (10.51,'03    /    Шахта S и проём T','A-S02  и  A-T03','Слева показана открытая бетонная шахта. Справа виден проём без стенок на жилых этажах. Сверху оба канала открыты.')]):
  x=90+370*i
  label(x-42,123,cap);p=section(u);sheet('Sect_A_%02d'%(i+1),p,(-2.5,-2.8,14,16.7));draw(p,x,523,k*1.6)
  text(x-42,620,sub,17,ink,1);text(x+277,620,('u = %.2f м'%u).replace('.',','),11,green,0,'r')
  para(x-42,647,s,310,12.7,18)
  if i<2:line(x+309,115,x+309,724)
 line(40,733,X-40,733)
 text(48,765,'За начало оси u принят левый торец крыла A со стороны входов. Каждый разрез проходит вдоль одной фиксированной координаты.',11,slate)
 foot('Разрез показывает только элементы, попавшие в секущую плоскость. Обратный марш находится в соседней плоскости.')
 head(13,'Сквозные технические каналы','14 каналов в реконструкции    /    3 типа')
 for i,(name,ttl,body) in enumerate([('Channel','V   /   5 кирпичных шахт','Стенки из светлого кирпича охватывают проём с трёх сторон. Открытая грань обращена в помещение.'),('Void','T   /   4 проёма в плите','Прямоугольные отверстия в основных крыльях оставлены без ограждений. По кромке видна толщина плиты.'),('OpenTop','Кровля   /   14 выходов','Бортики выполнены из бетона. Выходы продолжаются сквозь кровельное покрытие до открытого воздуха.')]):
  x=40+375*i;photo(name,x,110,360,262)
  text(x,407,ttl,17,ink,1);para(x,435,body,347,12.7,17)
 line(40,502,X-40,502)
 label(40,534,'РЕЕСТР ПО КРЫЛЬЯМ')
 for j,(r1,r2) in enumerate([('A   /   левое крыло','2 V   +   2 S   +   2 T'),('B   /   правое крыло','2 V   +   2 S   +   2 T'),('J   /   угловой блок','1 V   +   1 S'),('Просвет V в основных крыльях','0,56 × 0,60 м'),('Просвет S в основных крыльях','0,67 × 0,75 м'),('Просвет T в основных крыльях','0,54 × 0,70 м')]):
  row(40,569+34*j,r1,r2,483)
 label(580,534,'S   /   5 БЕТОННЫХ ШАХТ')
 para(580,562,'У каналов S такое же открытое сечение, как у V. Бетонные стенки оставлены без облицовки, ревизионных дверец и труб. Координаты всех прямоугольников записаны в drawings/channels.csv.',545)
 label(580,653,'ПРОВЕРКА ПОСЛЕ ЭКСПОРТА')
 para(580,681,'В каждой версии модели проверены девять точек на канал. Все 126 лучей достигли пола подвала на отметке −2,32 м. Ещё шесть лучей прошли через проход под угловым блоком. Результаты для BLEND и GLB приведены в drawings/validation.json.',545)
 foot('Открытое состояние задано по описанию пользователя. Число, форма и координаты каналов приняты для модели.')
 head(14,'Лоджии над сквозным проходом','Блок J    /    обратный ракурс')
 photo('Transition',40,109,586,538,False)
 label(40,681,'ВИД С ВНЕШНЕЙ СТОРОНЫ')
 para(40,708,'Внизу виден сквозной проход. На втором этаже одна широкая лоджия без центрального простенка. На трёх верхних уровнях бетонные панели с крошкой обрамляют по два проёма.',570,13,18)
 line(653,108,653,773)
 label(683,124,'НАРУЖНАЯ ПЛОСКОСТЬ ПЕРЕХОДА     /     1:100 НА A3')
 p=rear_elevation();sheet('J_Transition',p,(-.4,-.3,6.46,15.4));draw(p,691,583,k*2)
 dim(691,691+k*2*6.06,601,'6,06 м')
 for j,(num,sub) in enumerate([('01','Проход'),('02','Открытый пролёт'),('03','Парные проёмы'),('04','Парные проёмы'),('05','Парные проёмы')]):
  yy=583-(zlev(j+1)+1.55)*k*2
  line(870,yy,897,yy,slate,.75);text(909,yy+4,num,11,green,1);text(938,yy+4,sub,12,ink,1)
 row(683,649,'Пролёт на втором этаже','5,94 м',465)
 row(683,681,'Ширина одного проёма на этажах 3–5','1,58 м',465)
 row(683,713,'Глубина за лицевой панелью','1,42 м',465)
 para(683,751,'На рисунке показана только наружная плоскость. Со стороны двора стена над проходом остаётся глухой.',455,12,16)
 foot('По фото уточнена форма проёмов. Глубина лоджий, задние стенки и размеры приняты для модели.')
 head(15,'Переход между крыльями A и B','Блок J    /    фрагменты 1:125 на A3')
 line(591,108,591,764)
 for i,(f,name,ttl) in enumerate([(0,'J_B1','Подвал   /   −2,32 м'),(1,'J_F1','Первый этаж   /   +0,48 м'),(2,'J_F2_F5','Этажи 2–5   /   условная схема по F2')]):
  sff=k*1.6;yo=277+i*225;xo=350
  label(48,yo-159,ttl)
  view,clip=zoom_link(f);sheet(name,view,clip);draw(view,xo,yo,sff)
  text(xo-7.94*sff,yo+49,'A',11,ink,1,'c')
  text(xo+6.5*sff,yo-2.65*sff+4,'B',11,ink,1)
  text(xo-1.6*sff,yo-163,'J',11,ink,1,'c')
  # Whitespace separates each level.
 photo('InsideJ',621,110,529,317)
 label(621,457,'ВИД ИЗ J В СТОРОНУ B    /    ТРЕТИЙ ЭТАЖ')
 para(621,487,'Переход связывает крылья на одном уровне. Лестницы, промежуточные площадки и проёмы для них в блоке J отсутствуют. На каждом плане синяя линия проходит через открытые дверные проёмы.',512,13,18)
 label(621,570,'КАК ЧИТАТЬ ПЛАНЫ')
 para(621,598,'В подвале и на этажах 1–5 сохранены две технические шахты J. На первом этаже поперечный путь между крыльями пересекает наружный проход. К выходам на землю в модели заданы уклоны. На других этажах пол горизонтальный.',514,13,18)
 row(621,694,'Лестничные клетки в модели','A — 2      J — 0      B — 2',524)
 row(621,724,'Чистый проём на пути между крыльями','1,30 × 2,09 м',524)
 row(621,754,'Уровни с проверенным проходом','B1, F1, F2, F3, F4, F5',524)
 foot('Назначение перехода уточнено пользователем. Расположение проёмов, внутренние перегородки и уклоны приняты для модели.')
 head(16,'Фактура и источники','Материалы PBR    /    метры на один повтор')
 photo('Skin',40,110,543,311);photo('Detail',605,110,545,311)
 text(40,455,'Светлая кирпичная кладка',17,ink,1)
 para(40,484,'Кирпичи уложены со смещением на полдлины. Кладочный модуль со швом составляет 260 × 75 мм. На торцах и под кровлей есть участки с потемнением и следами воды.',520,13,18)
 text(605,455,'Бетон с каменной крошкой',17,ink,1)
 para(605,484,'Серая зернистая поверхность выделяет горизонтальные панели. Для торцов плит, лестниц и перемычек используется отдельный материал с менее выраженным рельефом.',523,13,18)
 line(40,552,X-40,552)
 label(40,580,'ТЕКСТУРЫ И МАСШТАБ')
 for j,(r1,r2) in enumerate([('Silicate  /  RainBrick','3,12 × 2,40 м'),('WashedStone','1,72 × 1,72 м'),('Cast  /  Closure','2,00 × 2,00 м'),('Bitumen','4,00 × 4,00 м')]):
  row(40,611+j*30,r1,r2,515)
 para(40,746,'Все карты созданы процедурно по виду материалов на фото. Цвет задан в sRGB, нормали в формате OpenGL.',515,12,16)
 label(605,580,'ПРОИСХОЖДЕНИЕ ДАННЫХ')
 para(605,611,'Фотографии из переписки задают силуэт, проёмы и отделку фасадов. В решении самоуправления указана площадь постройки 4 292,9 м². По этой цифре нельзя восстановить точные размеры стен.',526,12.6,17)
 url(605,689,'Решение № 88 от 12.08.2021, с. 1  /  кадастр 4460 004 2507 001','https://daugavpilsnovads.lv/Media/Default/documents/publiskie_dokumenti/Lemumi/2021/06_12_08_2021/88.pdf#page=1')
 url(605,717,'Издание самоуправления, январь 2025, с. 4  /  работы по сносу','https://www.augsdaugavasnovads.lv/lv/media/2486/download?attachment=#page=4')
 para(605,749,'Номер типового проекта не подтверждён. Инструкция по редактированию и исходные параметры находятся в архиве.',525,12,16)
 foot('Историческая визуализация. Для обмеров, строительства и технического обследования эти чертежи не предназначены.')
 c.save()
if __name__=='__main__':main()
