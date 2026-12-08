"""Manually authored query/evidence/reference facts; not production routing rules."""
import json
from pathlib import Path


def build():
    rows=[]
    def add(profile, query, evidence, fact, filtered=False):
        rows.append({'id':f'rag-{len(rows)+1:02d}','filename':'reference-'+profile+'.md',
            'query':query,'evidence_any':[evidence],'filtered':filtered,
            'facts':[{'id':'answer','text':fact}]})
    add('tapo-c220-v2','Tapo C220 V2 lắp được thẻ nhớ tối đa bao nhiêu?','microSD tối đa 512 GB','Thẻ microSD tối đa 512 GB, mua riêng.')
    add('tapo-c220-v2','Độ phân giải camera tham chiếu Tapo C220 V2 là bao nhiêu?','2K QHD 4 MP','2K QHD 4 MP.',True)
    add('tapo-c220-v2','Camera Tapo C220 V2 có được xác nhận chống nước để lắp ngoài trời không?','chứng nhận lắp ngoài trời hoặc chống nước','Tài liệu không xác nhận lắp ngoài trời hoặc chống nước.')
    add('xiaomi-standing-fan-2','Quạt Xiaomi Mi Smart Standing Fan 2 công suất định mức bao nhiêu?','công suất định mức 15 W','Công suất định mức 15 W, không phải điện đo tức thời.')
    add('xiaomi-standing-fan-2','Mi Smart Standing Fan 2 chỉnh được mấy mức gió trong app hãng?','100 mức chỉnh tốc độ','100 mức trong ứng dụng hãng, không tự quy đổi sang các mức HomeMate.',True)
    add('xiaomi-standing-fan-2','Quạt Xiaomi Fan 2 dùng Wi-Fi băng tần nào?','Wi-Fi 2,4 GHz IEEE','Wi-Fi 2,4 GHz IEEE 802.11 b/g/n.')
    add('sonos-era-100','Sonos Era 100 có nhận nhạc Bluetooth không?','Wi-Fi, Bluetooth và Apple AirPlay 2','Có hỗ trợ Bluetooth theo model tham chiếu.')
    add('sonos-era-100','Cắm dây âm thanh 3,5 mm thẳng vào USB-C của Sonos Era 100 được không?','Sonos Line-In Adapter','Cần Sonos Line-In Adapter và dây phù hợp, không cắm trực tiếp jack 3,5 mm vào USB-C.',True)
    add('sonos-era-100','Tắt microphone trên Sonos Era 100 có phải tắt âm lượng loa không?','tắt micro không phải tắt âm lượng loa','Không, tắt micro khác tắt âm lượng loa.')
    add('aqara-curtain-e1-track','Aqara Curtain Driver E1 bản ray kéo rèm nặng tối đa bao nhiêu?','12 kg','Tải kéo tối đa công bố 12 kg.')
    add('aqara-curtain-e1-track','Pin của Curtain Driver E1 Track có dung lượng bao nhiêu?','6000 mAh','Pin sạc 6000 mAh, sạc USB-C.',True)
    add('aqara-curtain-e1-track','Curtain Driver E1 bản ray có cần hub không?','cần hub Aqara tương thích','Dùng Zigbee 3.0 và cần hub Aqara tương thích.')
    add('aqara-roller-e1','Aqara Roller Shade Driver E1 là bộ kéo ray hay kéo dây hạt?','dây kéo dạng chuỗi hạt','Bộ dẫn động dây hạt của rèm cuốn, khác bộ kéo rèm trên ray.')
    add('aqara-u200','Aqara U200 kết nối Matter qua Wi-Fi hay Thread?','Matter over Thread','Matter over Thread, ứng dụng Aqara có Bluetooth.',True)
    add('tapo-l530e-v1','Bóng Tapo L530E V1 độ sáng trắng tối đa bao nhiêu lumen?','806 lumen','Độ sáng trắng tối đa 806 lumen.')
    add('tapo-p110-v1','Ổ cắm tham chiếu Tapo P110 V1 EU chịu tải tối đa bao nhiêu watt?','3680 W, 16 A','Tối đa 3680 W, 16 A; cần kiểm tra loại tải và biến thể.',True)
    add('samsung-du8000-43','TV Samsung UA43DU8000KXXV có bao nhiêu HDMI và USB-A?','3 cổng HDMI và 2 USB-A','Có 3 HDMI và 2 USB-A.')
    add('daikin-ftkf25zvmv','Chế độ DRY trên remote dòng Daikin FTKF dùng để làm gì?','DRY khử ẩm','DRY là chế độ khử ẩm.',True)
    return {'version':'rag-gold-v1','relevance_unit':'chunk containing the authored reference evidence in the specified product profile',
        'corpus_glob':'docs/knowledge/products/reference-*.md','queries':rows}


if __name__=='__main__':
    Path(__file__).with_name('rag-cases.json').write_text(json.dumps(build(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
