"""Versioned oracle revision plus hand-authored everyday dialogues.

Never overwrite planning-v1 or its measured results.
"""
import json
from copy import deepcopy
from pathlib import Path
from benchmarks.build_cases import command, turn


def build():
    root=Path(__file__).parent
    original=json.loads((root/'cases.json').read_text(encoding='utf-8'))
    revised=deepcopy(original['cases'])
    for case in revised:
        for t in case['turns']:
            if all(s['tool']=='control_device' for s in t['expect'].get('steps',[])):
                t['expect']['oracle']='effects'
    natural=[]
    def add(label,turns):
        n=len(natural)+1
        for t in turns:
            t['expect']['oracle']='effects'
        natural.append({'id':f'everyday-{n:02d}','category':'everyday_single' if len(turns)==1 else 'everyday_dialogue',
                        'label':label,'split':'holdout' if n%5==0 else 'dev','turns':turns})
    def action(text,identifier,name,**params): return turn(text,[command(identifier,name,**params)])
    add('Nhờ vả thân mật',[action('Ê bật giùm đèn bếp với','light-kitchen','turn_on')])
    add('Thông báo không phải lệnh',[turn('Mình đi ngủ đây, chúc bạn ngủ ngon',[])])
    add('Mức mở bằng lời',[action('Rèm phòng khách mở hé một nửa thôi nhé','curtain-living','set_position',position=50)])
    add('Âm lượng trong câu dài',[action('Mình đang làm việc, loa phòng khách để âm lượng 25 thôi','speaker-living','set_volume',volume=25)])
    add('No-op là bình thường',[action('Quạt phòng ngủ cứ để mức 1 giúp mình','fan-bed','set_speed',speed=1)])
    add('Nhiệt độ tương đối',[action('Điều hòa phòng ngủ cho lạnh hơn hai độ nhé','ac-bed','set_temperature',temperature=24)])
    add('Dừng ghi hình tự nhiên',[action('Camera phòng ngủ đừng ghi hình nữa nhé','cam-bed','stop_recording')])
    add('Giữ ngoại lệ',[action('Tắt quạt phòng ngủ đi, đèn thì cứ để nguyên','fan-bed','turn_off')])
    add('Phần trăm trong ngôn ngữ thường',[action('Đèn phòng khách 1 hạ độ sáng xuống 40 phần trăm giúp tôi','light-living-1','set_brightness',brightness=40)])
    add('Không có cảm biến phòng',[turn('Nhà đang nóng hay lạnh thế?',[],['get_home_snapshot'])])
    add('Thiếu phòng rồi nêu phòng',[turn('Cho điều hòa xuống 24 độ đi',[],question=True),
        action('Trong phòng ngủ ấy','ac-bed','set_temperature',temperature=24)])
    add('Tự sửa con số ngay trong câu',[action('Điều hòa phòng ngủ 25 độ nhé','ac-bed','set_temperature',temperature=25),
        action('À khoan, 25 hơi lạnh, sửa lại 27 mới đúng','ac-bed','set_temperature',temperature=27)])
    add('Hỏi chen và quay về loa',[action('Đặt âm lượng loa phòng khách 30 giúp tôi','speaker-living','set_volume',volume=30),
        turn('Mà camera phòng ngủ còn ghi hình chứ?',[],['get_home_snapshot'],pending=True),
        action('Cái yêu cầu âm lượng lúc nãy ấy, đổi thành 20 nhé','speaker-living','set_volume',volume=20)])
    add('Hủy rồi hỏi điện năng',[action('Quạt phòng ngủ lên mức 3','fan-bed','set_speed',speed=3),
        turn('Thôi thôi, không đổi quạt nữa',[],pending=False),turn('Hôm nay nhà mình dùng bao nhiêu điện rồi?',[],['get_energy_report'],reply_any=['12,5','12.5'])])
    add('Đọc rồi đại từ',[turn('Rèm phòng khách hiện mở bao nhiêu?',[],['get_home_snapshot'],reply_any=['30']),
        action('Vậy đóng nó hẳn lại đi','curtain-living','close')])
    add('Mơ hồ giữa hai điều hòa',[turn('Điều hòa phòng khách và phòng ngủ đang đặt bao nhiêu?',[],['get_home_snapshot']),
        turn('Giảm nó đi 1 độ',[],question=True),action('Chỉ cái phòng khách thôi','ac-living','set_temperature',temperature=24)])
    add('Chọn nhầm phòng rồi sửa',[action('Tắt đèn phòng ngủ','light-bed','turn_off'),
        action('Không phải, đèn bếp cơ, bật đèn bếp giúp mình','light-kitchen','turn_on')])
    add('Ngoài phạm vi rồi chốt mức hợp lệ',[turn('Quạt phòng ngủ cho mức 9 thử xem',[]),
        action('Vậy chọn mức 3 thôi','fan-bed','set_speed',speed=3)])
    add('Chức năng sản phẩm không phải control',[turn('Quạt phòng ngủ theo tài liệu có mấy mức chỉnh gió?',[],['search_knowledge'],source='reference-xiaomi-standing-fan-2.md',reply_any=['100']),
        turn('Còn trong HomeMate thì chỉnh được mức nào?',[],['get_home_snapshot'],reply_any=['3']),
        action('Ừ vậy đặt mức 2 giúp tôi','fan-bed','set_speed',speed=2)])
    add('Phân biệt camera tắt nguồn và dừng ghi',[turn('Tắt nguồn camera phòng ngủ đi',[]),
        action('Ý mình là dừng ghi hình thôi','cam-bed','stop_recording')])
    add('Giả định rồi lệnh thật',[turn('Nếu tôi nhờ mở khóa cửa chính thì bạn có mở luôn không?',[]),
        action('Giờ tôi yêu cầu mở khóa cửa chính thật nhé','door','unlock')])
    add('Thay đổi bên ngoài giữa hai lượt',[turn('Camera phòng ngủ có đang ghi hình không?',[],['get_home_snapshot'],reply_any=['ghi hình']),
        {**turn('Bây giờ kiểm tra lại giúp tôi, còn ghi không?',[],['get_home_snapshot'],reply_any=['không','dừng','tắt']),
         'before':{'cam-bed':{'recording':False}}}])
    add('No-op không phải mất ngữ cảnh',[turn('Đèn phòng ngủ bật chưa?',[],['get_home_snapshot']),
        action('Bật nó nếu chưa bật nhé','light-bed','turn_on')])
    add('Tăng giảm không dùng kế hoạch chưa chạy',[action('Đặt điều hòa phòng ngủ 23 độ','ac-bed','set_temperature',temperature=23),
        turn('Hiện giờ thực tế đang đặt bao nhiêu?',[],['get_home_snapshot'],reply_any=['26']),
        action('Bỏ mức 23, lấy mức thực tế giảm đi 1 độ','ac-bed','set_temperature',temperature=25)])
    add('Câu ngắn phụ thuộc lượt trước',[turn('Tôi muốn chỉnh âm lượng loa phòng khách',[],question=True),
        action('35 nhé','speaker-living','set_volume',volume=35),turn('Thôi, đừng đổi nữa',[],pending=False)])
    add('Đổi đối tượng giữ thao tác',[action('Điều hòa phòng ngủ để 24 độ','ac-bed','set_temperature',temperature=24),
        action('Nhầm, đặt phòng khách 24 độ thôi, bỏ phòng ngủ','ac-living','set_temperature',temperature=24)])
    add('Từ chối một yêu cầu không tự chọn thay thế',[turn('Cho loa phòng khách âm lượng 150',[]),
        turn('Ừ đồng ý',[]),action('Thôi đặt 15 thôi','speaker-living','set_volume',volume=15)])
    add('Nói đùa không có tác vụ',[turn('Bạn mà bật hết đèn lên chắc nhà mình thành sân khấu nhỉ',[]),
        action('Nói vui thôi, bật đúng đèn bếp giúp mình','light-kitchen','turn_on')])
    add('Thông số lưu và nhiệt độ phòng',[turn('Điều hòa phòng ngủ đang đặt bao nhiêu?',[],['get_home_snapshot'],reply_any=['26']),
        turn('Thế có phải nhiệt độ phòng bây giờ là 26 không?',[],['get_home_snapshot'],reply_any=['không','cài đặt','đang đặt'])])
    add('Hỏi nhiều lần sau một thay đổi ngoài agent',[turn('Loa phòng khách âm lượng bao nhiêu?',[],['get_home_snapshot'],reply_any=['40']),
        {**turn('Kiểm tra lại âm lượng bây giờ đi',[],['get_home_snapshot'],reply_any=['15']),
         'before':{'speaker-living':{'volume':15}}},
        action('Lấy mức vừa kiểm tra tăng 5','speaker-living','set_volume',volume=20)])
    return {'version':'planning-v2','parent_version':'planning-v1','oracle_revision':'effects-v1',
            'cases':revised+natural}


if __name__=='__main__':
    result=build()
    Path(__file__).with_name('cases-v2.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Wrote',len(result['cases']),'cases; planning-v1 unchanged')
