"""Independent 250Hz N647 viewer; M55 raw500 preprocessing and NPU convolution inference."""
from pathlib import Path
import argparse,datetime,json,queue,threading,time
import numpy as np
from ecg250_link import P,Link,load_package,canonical_int8,open_serial

def transport(manifest,args,port=None):
    if args.simulate:
        from ecg250_simulator import SimTransport
        return SimTransport(manifest)
    return open_serial(port or args.port,921600)

def serial_port_options(records):
    choices={};preferred=[];usb=[]
    for r in records:
        device=r['device'];description=r.get('description') or 'serial port'
        label=f'{device} | {description}';choices[label]=device
        if r.get('vid')==0x1a86 and r.get('pid')==0x7523 or 'CH340' in description.upper():preferred.append(label)
        if r.get('vid') is not None:usb.append(label)
    default=preferred[0] if len(preferred)==1 else usb[0] if len(usb)==1 else ''
    return choices,default

def metadata(manifest,samples,index,mode):
    return {'mode':mode,'sampling_rate_hz':250,'raw_sampling_rate_hz':500,'sample_index':index,'ecg_id':int(samples['ecg_id'][index]),
      'fold':9,'truth':[x for x,b in zip(manifest['labels'],samples['targets'][index]) if b],
      'reference_probabilities':samples['reference_probabilities'][index].astype(float).tolist(),
      'model_sha256':manifest['model_sha256'],'preprocessing_sha256':manifest['preprocessing_sha256'],
      'preprocessing_location':'board','board_validated':False}

def annotate(result,manifest,samples,index,mode):
    result.update(metadata(manifest,samples,index,mode))
    result['original_CPU_probabilities']=samples['fp32_probabilities'][index].astype(float).tolist()
    result['inference_backend']='PC ONNX Runtime; no compiled board-model execution' if mode=='simulation' else 'STM32N647 M55 resample/normalize + Neural-ART convolution + M55 QDQ tail'
    if 'probabilities' in result:
        p=np.asarray(result['probabilities']);ref=samples['reference_probabilities'][index]
        thresholds=np.asarray(manifest['thresholds'],np.float32)
        result['max_probability_difference']=float(np.max(np.abs(p-ref)))
        result['max_probability_difference_from_original_CPU']=float(np.max(np.abs(p-samples['fp32_probabilities'][index])))
        result['threshold_decisions_match_reference']=bool(np.array_equal(p>=thresholds,ref>=thresholds))
    if mode=='simulation':
        result['timing_is_host_simulation']=True
        result['cpu_execution_on_board']=False
    return result

class SessionLog:
    def __init__(self,manifest,mode):
        stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        self.path=P/'Evidence/serial_sessions'/f'session_{stamp}.json'
        self.data={'created_at':datetime.datetime.now().isoformat(),'mode':mode,
          'model_sha256':manifest['model_sha256'],'preprocessing_sha256':manifest['preprocessing_sha256'],
          'identity':None,'results':[],'errors':[],'board_validated':False}
    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.path.write_text(json.dumps(self.data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        return self.path

def gui(manifest,samples,args):
    import tkinter as tk
    from tkinter import ttk,messagebox
    import serial.tools.list_ports
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    import matplotlib
    matplotlib.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei','DejaVu Sans']
    matplotlib.rcParams['axes.unicode_minus']=False

    class App:
        def __init__(self):
            self.root=tk.Tk();self.root.title('N647 ECG · 250 Hz 三模型 INT8 · 板端预处理'+('【电脑模拟】' if args.simulate else ''))
            self.root.geometry('1140x860');self.root.minsize(1020,780)
            if args.ui_check:self.root.withdraw()
            self.messages=queue.Queue();self.link=None;self.transport=None;self.busy=False;self.closed=False
            self.index=args.sample;self.phase='idle';self.phase_start=time.monotonic();self.prep_verified=False
            self.log=SessionLog(manifest,'simulation' if args.simulate else 'physical_serial')
            self.port=tk.StringVar();self.lead=tk.StringVar(value=manifest['lead_names'][0]);self.jump=tk.StringVar(value=str(self.index))
            self.status=tk.StringVar(value='先连接，再点击“仅验证板端预处理”；通过后运行分类。')
            outer=ttk.Frame(self.root,padding=12);outer.pack(fill='both',expand=True)
            top=ttk.Frame(outer);top.pack(fill='x')
            ttk.Label(top,text='电脑模拟（不执行板端固件）' if args.simulate else '真实串口',font=('Microsoft YaHei',10,'bold')).pack(side='left',padx=(0,12))
            self.port_box=ttk.Combobox(top,textvariable=self.port,width=38,state='readonly');self.port_box.pack(side='left')
            ttk.Button(top,text='刷新串口',command=self.refresh_ports).pack(side='left',padx=8)
            ttk.Label(top,text='921600 · 8N1 · 无流控').pack(side='left',padx=8)
            self.connect=ttk.Button(top,text='连接',command=self.toggle_connection);self.connect.pack(side='left',padx=8)
            ttk.Label(outer,text='12 导联 · 250 Hz · 10 秒 · 三种子 INT8 · 原始波形传输 → 板端预处理 → NPU',font=('Microsoft YaHei',12,'bold')).pack(anchor='w',pady=(16,6))
            self.sample_label=ttk.Label(outer);self.sample_label.pack(anchor='w')
            row=ttk.Frame(outer);row.pack(fill='x',pady=8)
            ttk.Label(row,text='显示导联').pack(side='left')
            box=ttk.Combobox(row,textvariable=self.lead,values=manifest['lead_names'],width=8,state='readonly');box.pack(side='left',padx=8)
            box.bind('<<ComboboxSelected>>',lambda event:self.draw())
            ttk.Label(row,text='图中为原始 mV；发送 240000 字节原始 mV float32；板端完成500→250 Hz重采样、标准化和量化。').pack(side='left',padx=8)
            figure=Figure(figsize=(10,3.5),dpi=100);self.axes=figure.add_subplot(111)
            self.canvas=FigureCanvasTkAgg(figure,master=outer);self.canvas.get_tk_widget().pack(fill='both',expand=True)
            columns=('truth','cpu_reference','reference','device','threshold','decision')
            self.table=ttk.Treeview(outer,columns=columns,height=5)
            self.table.heading('#0',text='类别');self.table.column('#0',width=90,stretch=False)
            for name,title in zip(columns,['真实标签','原FP32集成参考','电脑 NPU转换图参考','芯片返回概率','判定阈值','芯片判断']):
                self.table.heading(name,text=title);self.table.column(name,width=165,anchor='center')
            self.table.pack(fill='x',pady=8)
            for name in manifest['labels']:self.table.insert('', 'end',iid=name,text=name,values=('',)*6)
            self.result_label=ttk.Label(outer,text='等待模型输入传输验证',font=('Microsoft YaHei',11,'bold'));self.result_label.pack(anchor='w',pady=6)
            self.progress=ttk.Progressbar(outer,maximum=100);self.progress.pack(fill='x',pady=5)
            actions=ttk.Frame(outer);actions.pack(fill='x',pady=6)
            self.prev=ttk.Button(actions,text='上一条',command=lambda:self.navigate(self.index-1));self.prev.pack(side='left')
            ttk.Entry(actions,textvariable=self.jump,width=6).pack(side='left',padx=6)
            self.go=ttk.Button(actions,text='跳转',command=lambda:self.navigate(self.jump.get()));self.go.pack(side='left')
            self.next=ttk.Button(actions,text='下一条',command=lambda:self.navigate(self.index+1));self.next.pack(side='left',padx=6)
            self.save=ttk.Button(actions,text='查看记录位置',command=self.show_log);self.save.pack(side='right')
            self.classify=ttk.Button(actions,text='发送并分类',command=lambda:self.send(False));self.classify.pack(side='right',padx=6)
            self.preprocess=ttk.Button(actions,text='仅验证板端预处理',command=lambda:self.send(True));self.preprocess.pack(side='right',padx=6)
            ttk.Label(outer,textvariable=self.status,wraplength=1090).pack(fill='x',pady=(8,0))
            self.refresh_ports();self.draw();self.set_busy(False)
            self.root.protocol('WM_DELETE_WINDOW',self.close);self.root.after(50,self.poll)
        def refresh_ports(self):
            previous=getattr(self,'port_choices',{}).get(self.port.get())
            self.port_records=[dict(device=p.device,description=p.description,vid=p.vid,pid=p.pid,hwid=p.hwid) for p in serial.tools.list_ports.comports()]
            self.port_choices,default=serial_port_options(self.port_records);self.port_box['values']=list(self.port_choices)
            retained=next((label for label,device in self.port_choices.items() if device==previous),None)
            self.port.set(retained or default)
        def set_busy(self,value):
            self.busy=value
            for button in [self.prev,self.go,self.next,self.connect]:button['state']='disabled' if value else 'normal'
            self.preprocess['state']='normal' if self.link and not value else 'disabled'
            self.classify['state']='normal' if self.link and self.prep_verified and not value and self.link.identity.get('model_status')==0 else 'disabled'
        def draw(self):
            truth=[x for x,b in zip(manifest['labels'],samples['targets'][self.index]) if b]
            self.sample_label['text']=f'折9联调样本 {self.index}/127 · ECG ID {samples["ecg_id"][self.index]} · 真实标签：'+('、'.join(truth) or '无')
            lead=manifest['lead_names'].index(self.lead.get());self.axes.clear()
            self.axes.plot(np.arange(5000)/500,samples['raw_mv'][self.index,lead],linewidth=.9)
            self.axes.set(xlabel='时间 / 秒',ylabel='原始电压 / mV',title=f'ECG {samples["ecg_id"][self.index]} · {self.lead.get()}')
            self.axes.grid(alpha=.2);self.canvas.figure.tight_layout();self.canvas.draw()
            for i,name in enumerate(manifest['labels']):
                self.table.item(name,values=('阳性' if samples['targets'][self.index,i] else '阴性',
                  f'{samples["fp32_probabilities"][self.index,i]:.2%}',f'{samples["reference_probabilities"][self.index,i]:.2%}','—',f'{manifest["thresholds"][i]:.3f}','—'))
        def navigate(self,index):
            if self.busy:return
            try:index=int(index)
            except ValueError:return
            if not 0<=index<len(samples['ecg_id']):return
            self.index=index;self.prep_verified=False;self.jump.set(str(index));self.draw();self.progress['value']=0;self.set_busy(False)
            self.result_label['text']='等待发送原始波形'
        def toggle_connection(self):
            if self.link:
                self.transport.close();self.transport=None;self.link=None;self.prep_verified=False
                self.connect['text']='连接';self.status.set('串口已断开');self.set_busy(False);return
            if not args.simulate and not self.port.get():messagebox.showinfo('串口','请选择 USB UART 的串口');return
            selected=self.port_choices.get(self.port.get(),'')
            self.log.data.update(port=selected,port_label=self.port.get(),baudrate=921600,available_ports=self.port_records)
            self.set_busy(True);self.status.set('正在连接并核对 N647 250 Hz 固件身份…')
            def work():
                t=None
                try:
                    t=transport(manifest,args,selected);link=Link(t,manifest);identity=link.handshake()
                    self.messages.put(('connected',(t,link,identity)))
                except Exception as e:
                    if t:t.close()
                    self.messages.put(('error',str(e)))
            threading.Thread(target=work,daemon=True).start()
        def send(self,only):
            if self.busy or not self.link:return
            self.set_busy(True);self.phase='upload';self.phase_start=time.monotonic();self.progress['value']=0
            self.result_label['text']='正在上传原始 float32 波形，随后执行板端预处理…';index=self.index;link=self.link
            def work():
                try:
                    q=canonical_int8(samples['ecg'][index],manifest)
                    r=link.predict(samples['raw_mv'][index],q,int(samples['ecg_id'][index]),preprocess_only=only,readback=True,
                                   progress=lambda stage,v:self.messages.put(('progress',(stage,v))))
                    self.messages.put(('result',annotate(r,manifest,samples,index,self.log.data['mode'])))
                except Exception as e:self.messages.put(('error',str(e)))
            threading.Thread(target=work,daemon=True).start()
        def show_log(self):
            path=self.log.save();messagebox.showinfo('验证记录',f'结果和错误自动保存，每次启动使用独立文件：\n{path}')
        def poll(self):
            if self.closed:return
            while not self.messages.empty():
                kind,value=self.messages.get()
                if kind=='connected':
                    self.transport,self.link,identity=value;self.log.data['identity']=identity;self.log.save()
                    self.connect['text']='断开';self.status.set('身份核对成功。先点击“仅验证板端预处理”。'+(f' 模型检查状态：{identity["model_status"]}。' if identity['model_status'] else ''))
                    self.set_busy(False)
                elif kind=='progress':
                    phase,v=value
                    if phase!=self.phase:self.phase=phase;self.phase_start=time.monotonic()
                    if v is not None:self.progress['value']=v*100
                elif kind=='error':
                    self.log.data['errors'].append({'time':datetime.datetime.now().isoformat(),'phase':self.phase,'message':value})
                    self.log.save();self.result_label['text']='操作失败';self.status.set(value+'；错误已保存。');self.phase='idle';self.set_busy(False)
                elif kind=='result':
                    self.log.data['results'].append(value);self.log.save();self.phase='idle'
                    if value['operation']=='input_check':
                        good=value['quantized_values_identical'] and value['quantized_crc_matches'];self.prep_verified=good
                        self.result_label['text']=('板端预处理：12000 个 INT8 值逐值一致' if good else f'输入不一致：{value["quantized_different_values"]} 个值有差异')
                        timing='板端预处理'
                        self.status.set(f'{timing} {value["preprocessing_ms"]} ms；上传 {value["upload_seconds"]:.2f} s；量化输入已完整读回核对。'+(' 模拟结果不代表 N647 已验收。' if args.simulate else ' 可以继续运行分类。' if good else ' 先检查输入传输，不运行分类。'))
                    else:
                        if not value.get('quantized_values_identical',False):self.prep_verified=False
                        self.result_label['text']=('电脑模拟结果：' if args.simulate else '芯片结果：')+('、'.join(value['predicted_labels']) or '无标签达到阈值')
                        for i,name in enumerate(manifest['labels']):
                            row=list(self.table.item(name,'values'));row[3]=f'{value["probabilities"][i]:.2%}';row[5]='阳性' if value['mask']&(1<<i) else '阴性';self.table.item(name,values=row)
                        self.status.set(('电脑模拟；' if args.simulate else '')+f'板端预处理 {value["preprocessing_ms"]} ms；推理 {value["inference_ms"]} ms；上传 {value["upload_seconds"]:.2f} s；量化输入CRC'+('一致' if value['quantized_crc_matches'] else '不一致')+f'；最大概率差 {value["max_probability_difference"]:.3e}；阈值判定'+('一致' if value['threshold_decisions_match_reference'] else '不同')+f'；对原CPU参考最大差 {value["max_probability_difference_from_original_CPU"]:.3e}。记录已自动保存。')
                    self.set_busy(False)
            if self.busy and self.phase!='idle':
                elapsed=time.monotonic()-self.phase_start
                labels={'upload':f'上传原始波形 {self.progress["value"]:.1f}%','input_checking':'N647 正在执行滤波、标准化和INT8量化','inference':'NPU 正在推理','readback':'正在读回 12000 字节量化输入'}
                self.status.set(labels.get(self.phase,self.phase)+f' · 当前阶段 {elapsed:.1f} 秒')
            self.root.after(50,self.poll)
        def close(self):
            self.closed=True
            if self.transport:self.transport.close()
            if self.log.data['identity'] or self.log.data['results'] or self.log.data['errors']:self.log.save()
            self.root.destroy()

    app=App()
    if args.ui_check:
        app.root.update_idletasks();assert len(app.table.get_children())==5
        assert app.link is None and str(app.preprocess['state'])=='disabled'
        app.navigate(127);app.navigate(0);app.close();print('GUI initialized without opening a serial port.');return
    app.root.mainloop()

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--simulate',action='store_true');ap.add_argument('--headless',action='store_true')
    ap.add_argument('--ui-check',action='store_true',help=argparse.SUPPRESS);ap.add_argument('--port');ap.add_argument('--sample',type=int,default=0)
    ap.add_argument('--input-only',dest='preprocess_only',action='store_true');args=ap.parse_args()
    m,s=load_package()
    if not 0<=args.sample<128:raise ValueError('样本索引应在 0～127')
    if args.headless:
        t=None;log=SessionLog(m,'simulation' if args.simulate else 'physical_serial');log.data.update(port=args.port,baudrate=921600)
        try:
            t=transport(m,args);link=Link(t,m);log.data['identity']=link.handshake();i=args.sample
            r=link.predict(s['raw_mv'][i],canonical_int8(s['ecg'][i],m),int(s['ecg_id'][i]),preprocess_only=args.preprocess_only)
            r=annotate(r,m,s,i,log.data['mode']);log.data['results'].append(r)
            print(json.dumps(r,ensure_ascii=False,indent=2))
        except Exception as e:log.data['errors'].append({'message':str(e)});raise
        finally:
            if t:t.close()
            print('记录：',log.save())
    else:gui(m,s,args)
if __name__=='__main__':main()
