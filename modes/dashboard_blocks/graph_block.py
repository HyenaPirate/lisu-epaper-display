"""Timestamped, monochrome graph. HA owns sampling and persistent history."""
from datetime import datetime
from .block import Block


class GraphBlock(Block):
    def __init__(self, config):
        super().__init__(config)
        for k, default, low, high in (("samples",96,2,288), ("interval_minutes",15,1,1440),
                                      ("precision",1,0,6)):
            v = config.get(k, default)
            if type(v) is not int or not low <= v <= high:
                raise ValueError(f"{k} must be {low}–{high}")
            setattr(self, k, v)
        self.offline = False

    def clear_data(self):
        # Keep the last trace on a temporary MQTT disconnect.
        self.offline = True

    def update_data(self, data):
        points = data.get("points", [])
        if not isinstance(points, list) or len(points) > self.samples:
            raise ValueError("Invalid graph history size")
        prev = 0
        for pair in points:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("Invalid graph point")
            stamp, v = pair
            if type(stamp) is not int or not prev < stamp <= 4102444800:
                raise ValueError("Expected increasing Unix timestamps")
            if v is not None and (type(v) not in (int,float) or not abs(v) <= 1e100):
                raise ValueError("Invalid graph value")
            prev = stamp
        super().update_data(data)
        self.offline = False

    def render(self, width, height):
        page, draw, (x,y,r,b) = self.create_image(width,height)
        w,h = r-x,b-y
        points = self.data.get("points",[])
        title = self.config.get("title") or self.data.get("name") or "Graph"
        unit = self.config.get("unit",self.data.get("unit",""))
        def fmt(v):
            return f"{v:.{self.precision}f}" if abs(v)<1e7 else f"{v:.2g}"
        def text(value,l,t,right,bottom,px,bold=False):
            self.draw_text(draw,value,(int(l),int(t),int(right),int(bottom)),bold=bold,max_size=int(px))
        latest = points[-1][1] if points else None
        value = fmt(latest)+(" "+unit if unit else "") if latest is not None else "Unavailable"
        if self.offline:
            title = str(title)+" · OFFLINE"
        if w < 126 or h < 78:
            text(title,x,y,r,y+h*.34,18,True)
            text(value,x,y+h*.42,r,b,36,True)
            return page
        header = min(50,max(17,h//5))
        text(title,x,y,x+w*.58,y+header,header*.59,True)
        text(value,x+w*.59,y,r,y+header,header*.72,True)
        vals = [v for _,v in points if v is not None]
        if len(vals)<2:
            message = ("Waiting for next sample" if vals else
                       "No numeric readings" if points else "Waiting for Home Assistant")
            text(message,x,y+header+4,r,b,20)
            return page
        lo,hi = min(vals),max(vals)
        if hi==lo:
            pad=max(10**(-self.precision),abs(lo)*.01)
            lo,hi=lo-pad,hi+pad
        font=min(18,max(9,w//26),max(9,h//10))
        left=x+min(w//4,max(28,round(font*3.4)))
        right=r-5
        top=y+header+font//2+5
        bottom=b-font-9
        first,last=points[0][0],points[-1][0]
        def px(t):
            return left+round((right-left)*(t-first)/(last-first))
        def py(v):
            return bottom-round((bottom-top)*(v-lo)/(hi-lo))
        for fraction in ([0,.5,1] if bottom-top>=50 else [0,1]):
            v=lo+(hi-lo)*fraction
            cy=py(v)
            text(fmt(v),x,cy-font*.58,left-6,cy+font*.58,font)
            for u in range(left,right,7):
                draw.line((u,cy,min(u+2,right),cy),fill=0)
        draw.line((left,top,left,bottom,right,bottom),fill=0)
        overnight = datetime.fromtimestamp(first).date() != datetime.fromtimestamp(last).date()
        datefmt = "%d %b" if last-first >= 48*3600 else "%d %H:%M" if overnight else "%H:%M"
        ticks = min(len(points), 5 if w >= 580 else 3 if w >= 275 else 2)
        for i in range(ticks):
            stamp = points[round((len(points)-1)*i/(ticks-1))][0]
            cx = px(stamp)
            draw.line((cx,bottom,cx,bottom+3),fill=0)
            span = min((right-left)/ticks-2, font*(5.2 if overnight else 3.6))
            a = min(right-span, max(left, cx-span/2))
            if i not in (0,ticks-1) and (a < left+span or a+span > right-span):
                continue
            text(datetime.fromtimestamp(stamp).strftime(datefmt),a,bottom+5,a+span,b,font)
        prev=None
        step=self.interval_minutes*60
        for stamp,v in points:
            if v is None:
                prev=None
                continue
            cx,cy=px(stamp),py(v)
            if prev and stamp//step-prev[0]//step==1:
                draw.line((prev[1],prev[2],cx,cy),fill=0,width=3 if w>=320 else 2)
            radius=3 if stamp==last else 1
            draw.ellipse((cx-radius,cy-radius,cx+radius,cy+radius),fill=0)
            prev=(stamp,cx,cy)
        return page
