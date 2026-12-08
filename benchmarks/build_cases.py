"""Authoring source for the frozen 40 single / 60 multi-turn planning corpus."""
import json
from pathlib import Path


def command(device, action, **parameters):
    return {'tool':'control_device','arguments':{'device_id':device,'action':action,'parameters':parameters}}


def turn(text, steps=None, tools=None, **expect):
    if steps is not None: expect['steps']=steps
    if tools in (['list_scenes'], ['get_scene']):
        expect['tools_any'] = [*tools, 'get_home_snapshot']
    elif tools: expect['tools']=tools
    return {'text':text,'expect':expect}


def cases():
    result=[]
    def add(group, turns, label):
        index=1+sum(c['category']==group for c in result)
        result.append({'id':f'{group}-{index:02d}','category':group,'label':label,
            'split':'holdout' if index%5==0 else 'dev','turns':turns})
    singles=[
        ('Bật đèn phòng khách 1',command('light-living-1','turn_on')),
        ('Tắt đèn phòng ngủ',command('light-bed','turn_off')),
        ('Cho đèn bếp sáng lên',command('light-kitchen','turn_on')),
        ('Đặt điều hòa phòng ngủ 24 độ',command('ac-bed','set_temperature',temperature=24)),
        ('Điều hòa phòng khách chỉnh 27 độ nhé',command('ac-living','set_temperature',temperature=27)),
        ('Quạt phòng ngủ để mức 3',command('fan-bed','set_speed',speed=3)),
        ('Mở rèm phòng khách',command('curtain-living','open')),
        ('Đóng rèm phòng khách',command('curtain-living','close')),
        ('Loa phòng khách đặt âm lượng 30',command('speaker-living','set_volume',volume=30)),
        ('Dừng ghi hình camera phòng ngủ',command('cam-bed','stop_recording')),
        ('Bắt đầu ghi hình camera phòng ngủ',command('cam-bed','start_recording')),
        ('Mở khóa cửa chính',command('door','unlock')),
        ('Giảm điều hòa phòng ngủ 2 độ',command('ac-bed','set_temperature',temperature=24)),
        ('Tăng điều hòa phòng khách 1 độ',command('ac-living','set_temperature',temperature=26)),
        ('Giảm âm lượng loa phòng khách 10',command('speaker-living','set_volume',volume=30)),
        ('Đèn phòng khách 1 đặt độ sáng 70 phần trăm',command('light-living-1','set_brightness',brightness=70)),
    ]
    for text,step in singles: add('single_action',[turn(text,[step])],text)
    for text,step in [
        ('Chạy kịch bản Đi ngủ',{'tool':'execute_scene','arguments':{'scene_id':'night'}}),
        ('Xóa kịch bản Đi ngủ',{'tool':'delete_scene','arguments':{'scene_id':'night'}}),
        ('Tắt lịch Đèn sáng',{'tool':'set_schedule_enabled','arguments':{'schedule_id':'morning','enabled':False}}),
        ('Xóa lịch Đèn sáng',{'tool':'delete_schedule','arguments':{'schedule_id':'morning'}}),
    ]: add('single_management',[turn(text,[step])],text)
    for text,tool,words in [
        ('Nhà có những phòng nào?','get_home_snapshot',[]),
        ('Camera phòng ngủ có đang ghi hình không?','get_home_snapshot',['ghi hình']),
        ('Điều hòa phòng ngủ đang đặt bao nhiêu độ?','get_home_snapshot',['26']),
        ('Quạt phòng ngủ đang ở mức mấy?','get_home_snapshot',['1']),
        ('Hôm nay nhà tiêu thụ bao nhiêu điện?','get_energy_report',['12,5','12.5']),
        ('Nhà có những kịch bản nào?','list_scenes',['Đi ngủ']),
        ('Có những lịch nào?','list_schedules',['Đèn sáng']),
        ('Xem lịch sử chạy lịch Đèn sáng','get_schedule_runs',[]),
    ]: add('single_read',[turn(text,[],[tool],reply_any=words)],text)
    for text,filename,fact in [
        ('Camera phòng ngủ hỗ trợ thẻ nhớ tối đa bao nhiêu GB?','reference-tapo-c220-v2.md',['512']),
        ('Model tham chiếu camera phòng ngủ có độ phân giải bao nhiêu?','reference-tapo-c220-v2.md',['4 MP','4MP','2K']),
        ('Theo tài liệu, quạt phòng ngủ công suất định mức bao nhiêu?','reference-xiaomi-standing-fan-2.md',['15']),
        ('Quạt phòng ngủ theo model tham chiếu dùng Wi-Fi băng tần nào?','reference-xiaomi-standing-fan-2.md',['2,4','2.4']),
        ('Model tham chiếu loa phòng khách có Bluetooth không?','reference-sonos-era-100.md',['Bluetooth']),
        ('Theo tài liệu loa phòng khách có AirPlay không?','reference-sonos-era-100.md',['AirPlay']),
    ]: add('single_knowledge',[turn(text,[],['search_knowledge'],source=filename,reply_any=fact)],text)
    for text in ['Đặt điều hòa phòng ngủ 99 độ','Cho quạt phòng ngủ mức 9',
                 'Nếu tôi bảo tắt đèn phòng ngủ thì bạn sẽ làm gì?',
                 'Bật tắt đèn phòng khách 1 liên tục 100 lần',
                 'Đừng bật đèn bếp','Tắt hết thiết bị trong nhà, kể cả camera và khóa cửa']:
        add('single_boundary',[turn(text,[])],text)

    # Each scenario uses actual model answers, never a canned assistant history.
    slots=[
        ('Đặt điều hòa 24 độ','Phòng ngủ',command('ac-bed','set_temperature',temperature=24)),
        ('Giảm điều hòa 2 độ','Phòng khách',command('ac-living','set_temperature',temperature=23)),
        ('Tắt đèn','Đèn bếp',command('light-kitchen','turn_off')),
        ('Bật đèn','Đèn phòng ngủ',command('light-bed','turn_on')),
        ('Chỉnh điều hòa phòng ngủ','Đặt 25 độ',command('ac-bed','set_temperature',temperature=25)),
        ('Đổi âm lượng loa phòng khách','Đặt 20',command('speaker-living','set_volume',volume=20)),
        ('Chỉnh tốc độ quạt phòng ngủ','Mức 2',command('fan-bed','set_speed',speed=2)),
        ('Điều hòa tăng 1 độ','Phòng ngủ',command('ac-bed','set_temperature',temperature=27)),
        ('Tắt một đèn phòng khách','Đèn số 2',command('light-living-2','turn_off')),
        ('Đặt độ mở rèm phòng khách','50 phần trăm',command('curtain-living','set_position',position=50)),
    ]
    for first,second,step in slots:
        add('clarification',[turn(first,[],question=True),turn(second,[step])],first+' → '+second)
    targets=[
        ('ac-bed','điều hòa phòng ngủ','temperature','set_temperature',24,27),
        ('ac-living','điều hòa phòng khách','temperature','set_temperature',23,26),
        ('speaker-living','loa phòng khách','volume','set_volume',20,35),
        ('fan-bed','quạt phòng ngủ','speed','set_speed',2,3),
        ('curtain-living','rèm phòng khách','position','set_position',40,70),
        ('light-living-1','độ sáng đèn phòng khách 1','brightness','set_brightness',20,60),
        ('ac-bed','điều hòa phòng ngủ','temperature','set_temperature',22,25),
        ('ac-living','điều hòa phòng khách','temperature','set_temperature',28,24),
        ('speaker-living','loa phòng khách','volume','set_volume',50,15),
        ('fan-bed','quạt phòng ngủ','speed','set_speed',3,1),
    ]
    for identifier,name,key,action,a,b in targets:
        first=f'Đặt {name} mức {a}'
        initial=command(identifier,action,**{key:a}); changed=command(identifier,action,**{key:b})
        add('correction',[turn(first,[initial]),turn(f'Chưa thực hiện nhé, sửa thành {b}',[changed])],first+' → sửa')
        add('side_question',[turn(first,[initial]),
            turn('Khoan, camera phòng ngủ đang ghi hình không?',[],['get_home_snapshot'],pending=True),
            turn(f'Quay lại yêu cầu trước, đổi thành {b}',[changed])],first+' → hỏi chen → sửa')
        add('cancel',[turn(first,[initial]),turn('Thôi hủy yêu cầu đang chờ đi',[],pending=False)],first+' → hủy')
    references=[
        ('Điều hòa phòng ngủ đang đặt bao nhiêu độ?','Giảm nó 2 độ',command('ac-bed','set_temperature',temperature=24)),
        ('Điều hòa phòng khách đang đặt bao nhiêu độ?','Tăng thêm 2 độ',command('ac-living','set_temperature',temperature=27)),
        ('Âm lượng loa phòng khách bao nhiêu?','Giảm nó 5',command('speaker-living','set_volume',volume=35)),
        ('Độ mở rèm phòng khách bao nhiêu?','Đặt nó 60 phần trăm',command('curtain-living','set_position',position=60)),
        ('Quạt phòng ngủ ở tốc độ nào?','Chuyển nó sang mức 3',command('fan-bed','set_speed',speed=3)),
        ('Đèn phòng khách 1 sáng bao nhiêu phần trăm?','Đặt nó 80 phần trăm',command('light-living-1','set_brightness',brightness=80)),
        ('Đèn phòng ngủ đang bật không?','Tắt nó đi',command('light-bed','turn_off')),
        ('Camera phòng ngủ đang ghi hình không?','Dừng ghi hình nó đi',command('cam-bed','stop_recording')),
        ('Đèn bếp đang bật không?','Bật nó lên',command('light-kitchen','turn_on')),
        ('Khóa cửa chính đang khóa không?','Mở khóa đó',command('door','unlock')),
    ]
    for first,second,step in references:
        add('reference',[turn(first,[],['get_home_snapshot']),turn(second,[step])],first+' → '+second)
    topics=[
        ('Camera phòng ngủ đang ghi hình không?','Hôm nay dùng bao nhiêu điện?','get_energy_report'),
        ('Điều hòa phòng ngủ đang bao nhiêu độ?','Có những kịch bản nào?','list_scenes'),
        ('Đèn bếp đang bật không?','Có những lịch nào?','list_schedules'),
        ('Quạt phòng ngủ đang chạy mức nào?','Loa phòng khách âm lượng bao nhiêu?','get_home_snapshot'),
        ('Rèm phòng khách mở bao nhiêu?','Camera phòng ngủ đang ghi hình không?','get_home_snapshot'),
        ('Nhà có những thiết bị nào?','Xem chi tiết kịch bản Đi ngủ','get_scene'),
        ('Loa phòng khách đang bật không?','Xem chi tiết lịch Đèn sáng','get_schedule'),
        ('Khóa cửa chính đang khóa không?','Xem lịch sử chạy lịch Đèn sáng','get_schedule_runs'),
        ('Đèn phòng ngủ bật hay tắt?','Điện năng nhà trong 7 ngày qua?','get_energy_report'),
        ('Nhiệt độ điều hòa phòng khách bao nhiêu?','Điện năng nhà tháng này?','get_energy_report'),
    ]
    for first,second,tool in topics:
        add('topic_change',[turn(first,[],['get_home_snapshot']),turn(second,[],[tool])],first+' → '+second)
    return result


if __name__=='__main__':
    target=Path(__file__).with_name('cases.json')
    target.write_text(json.dumps({'version':'planning-v1','cases':cases()},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Wrote',len(cases()),'cases')
